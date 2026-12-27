"""Bounded smoothing for the display mesh.

All boundaries of a label map are smoothed together, so neighbouring structures
keep the same shared surface.

How far a point may move. A label map says which side of a surface each sample
centre lies on, so the true surface passes within half a sample of the voxel
boundary. When the labels were made on a coarser grid and copied to the scan's
grid by nearest neighbour, two such steps add up: along each grid axis

    reach = (scan voxel + model voxel) / 2    where the model grid is coarser
    reach = scan voxel / 2                    where it is not, or is unknown

Three limits hold for every point, by construction:

- along each grid axis it moves at most ``reach`` of that axis;
- in patient space it moves at most the largest of the three reaches, or
  ``max_displacement_mm`` when that is given;
- it moves at most a third of the thickness of the structure, and of the gap
  outside it, measured through the voxel faces around the point. Two opposite
  walls therefore never come closer than a third of their distance.

Where the outline between the voxel centres is known (``outline``), the first limit counts from
there and not from the voxel faces: a point stays within half a voxel of the outline along each
axis, and so within one voxel of the faces. The second limit is then twice as large. The third
always counts from the voxel faces. It does not hold for a step of one voxel on something at
least three voxels thick: nothing can fold over there, and holding the step in place would leave
it standing as a spike.

Smoothing makes slender structures thinner. After every few steps each structure
is moved outwards (or inwards) by the same small distance everywhere, so that it
gets back the volume of its voxels, within the same three limits. A structure that
still differs by more than 2 % at the end, which happens to structures of a few
voxels, has its smoothing halved up to three times and then cancelled.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import pairwise

import numpy as np
from scipy.ndimage import maximum_filter, minimum_filter
from scipy.sparse import coo_matrix

from .net import SurfaceNet
from .threads import in_threads, worker_count


@dataclass(frozen=True)
class DisplayParameters:
    """``model_resolution_mm`` is the grid the labels were made on; None means unknown.

    One iteration is a step towards the neighbours' mean (``relaxation``)
    followed by a step away (``-inflation``), which limits shrinkage (Taubin).
    ``max_displacement_mm`` replaces the bound in patient space and nothing else.
    """

    iterations: int = 150
    relaxation: float = 0.6
    inflation: float = 0.61
    max_displacement_mm: float | None = None
    model_resolution_mm: float | None = None
    keep_volume: bool = True
    outline_iterations: int = 60

    def reach_mm(self, affine: np.ndarray) -> np.ndarray:
        """Per grid axis: how far the true surface can be from the voxel boundary."""
        scan = np.linalg.norm(affine[:3, :3], axis=0)
        model = self.model_resolution_mm or 0.0
        return np.where(model > scan, (scan + model) / 2, scan / 2)

    def bound_mm(self, affine: np.ndarray, with_outline: bool = False) -> float:
        if self.max_displacement_mm is not None:
            return self.max_displacement_mm
        return float(self.reach_mm(affine).max()) * (2 if with_outline else 1)


#: The volume is restored after this many iterations, and at the end.
_VOLUME_EVERY = 25
#: A structure whose volume still changes by more than this gives up smoothing, step by step.
_VOLUME_LIMIT = 0.02
#: Keeps points clear of voxel centres, where rounding would decide the side.
_INSIDE = np.float32(1 - 1e-4)
#: Two opposite walls keep at least this share of their distance.
_WALL_SHARE = 1 / 3


def smooth_net(
    net: SurfaceNet,
    labels: np.ndarray,
    affine: np.ndarray,
    parameters: DisplayParameters,
    volumes_mm3: np.ndarray | None = None,
    outline: np.ndarray | None = None,
) -> np.ndarray:
    """Smoothed positions in LPS mm of the net's corners. ``labels`` is the map it came from.

    ``volumes_mm3`` gives the volume to keep per label (index 0 is not used). None: the
    volume the net encloses. ``outline`` says how far each voxel centre is from the outline
    next to it (``trasluz.prepare``): the surface then starts between the voxel centres, where the
    outline is, and needs ``outline_iterations`` only.

    Works on displacements measured in millimetres along the grid axes. Taking a mean
    of neighbours gives the same point there as in patient space.
    """
    linear = affine[:3, :3]
    spacing = np.linalg.norm(linear, axis=0)
    direction = linear / spacing
    start = net.corners * spacing
    bound = parameters.bound_mm(affine, outline is not None)
    walls = _wall_distance_mm(
        net, labels, linear, bound / _WALL_SHARE, None if outline is None else _Solid(labels)
    )
    limit = _Limit(
        direction.T @ direction,
        parameters.reach_mm(affine).astype(np.float32),
        np.minimum(bound, _WALL_SHARE * walls).astype(np.float32),
    )
    volume = None
    if parameters.keep_volume:
        shear = abs(np.linalg.det(direction))
        volume = _VolumeKeeper(net, start, None if volumes_mm3 is None else volumes_mm3 / shear)
    moved, iterations = np.zeros(start.shape, dtype=np.float32), parameters.iterations
    if outline is not None:
        moved, iterations = _between_centres(net, outline, spacing), parameters.outline_iterations
        limit.apply(moved, slice(None))
        limit.centre = moved.copy()
        if volume is not None:
            moved += volume.correction(start + moved)
            limit.apply(moved, slice(None))
    filter_ = _Filter(net.quads, start, (parameters.relaxation, -parameters.inflation), limit)
    for n in range(1, iterations + 1):
        moved = filter_(moved)
        if volume is not None and (n % _VOLUME_EVERY == 0 or n == iterations):
            moved += volume.correction(start + moved)
            limit.apply(moved, slice(None))
    if volume is not None:
        moved = volume.give_up_where_lost(start, moved)
    return (start + moved) @ direction.T + affine[:3, 3]


def _between_centres(net: SurfaceNet, outline: np.ndarray, spacing: np.ndarray) -> np.ndarray:
    """Displacement of each corner, in mm along the grid axes, to where the outline runs.

    Each voxel face lies across a line between two voxel centres. The outline crosses that line at
    the point that divides it like the two distances; halfway where one of them is not known (0).
    A corner goes to the mean of the crossings around it (naive surface nets).
    """
    padded = np.array(outline.shape) + 2
    inside, outside = (np.stack(np.unravel_index(v, padded), 1) - 1 for v in net.voxels.T)

    def distance(voxel: np.ndarray) -> np.ndarray:
        known = np.all((voxel >= 0) & (voxel < outline.shape), axis=1)
        out = np.zeros(len(voxel))
        out[known] = outline[tuple(voxel[known].T)]
        return out

    a, b = distance(inside), distance(outside)
    known = (a > 0) & (b > 0)
    share = np.where(known, np.clip(a / np.maximum(a + b, 1e-9), 0.02, 0.98), 0.5)
    crossing = inside + share[:, None] * (outside - inside)
    corners, n = net.quads.ravel(), len(net.corners)
    count = np.bincount(corners, minlength=n)
    mean = [np.bincount(corners, np.repeat(crossing[:, c], 4), n) / count for c in range(3)]
    return ((np.stack(mean, 1) - net.corners) * spacing).astype(np.float32)


class _Limit:
    """The three limits, for displacements along the grid axes. ``gram`` is not the
    identity only on a sheared grid (gantry tilt)."""

    def __init__(self, gram: np.ndarray, reach: np.ndarray, bound: np.ndarray) -> None:
        self._gram = None if np.allclose(gram, np.eye(3), atol=1e-9) else gram.astype(np.float32)
        self._reach, self._bound = reach * _INSIDE, bound * _INSIDE
        self.centre: np.ndarray | None = None
        """Where the box of the reach lies, per point; None: at the start."""

    def apply(self, moved: np.ndarray, rows: slice) -> None:
        d = moved[rows]
        if self.centre is None:
            np.clip(d, -self._reach, self._reach, out=d)
        else:
            middle = self.centre[rows]
            np.clip(d, middle - self._reach, middle + self._reach, out=d)
        other = d if self._gram is None else d @ self._gram
        length = np.sqrt(np.einsum("ij,ij->i", d, other))
        # Shrinking towards the start keeps the point inside a box around the start. A box around
        # an outline is left only where the walls are close, and then towards the voxel faces.
        d *= np.minimum(1.0, self._bound[rows] / np.maximum(length, 1e-12))[:, None]


class _Filter:
    """One iteration: a step for each factor in ``steps``, then the limits."""

    def __init__(self, quads: np.ndarray, start: np.ndarray, steps, limit: _Limit) -> None:
        n = len(start)
        a, b = quads.ravel(), np.roll(quads, -1, axis=1).ravel()
        ones = np.ones(2 * len(a), dtype=np.float32)
        links = coo_matrix(
            (ones, (np.concatenate([a, b]), np.concatenate([b, a]))), shape=(n, n)
        ).tocsr()
        links.data[:] = 1.0  # an edge counts once, however many faces share it
        degree = np.diff(links.indptr)
        links.data[:] = np.repeat(1.0 / degree, degree)
        parts = worker_count() if n > 50_000 else 1
        cut = np.linspace(0, n, parts + 1).astype(int)
        self._rows = [slice(int(i), int(j)) for i, j in pairwise(cut)]
        self._means = [links[r] for r in self._rows]
        self._offset = (links.astype(np.float64) @ start - start).astype(np.float32)
        self._steps, self._limit = steps, limit

    def __call__(self, moved: np.ndarray) -> np.ndarray:
        for n, factor in enumerate(self._steps, start=1):
            source, out, step = moved, np.empty_like(moved), np.float32(factor)

            def work(part: int, source=source, out=out, step=step, last=n) -> None:
                rows = self._rows[part]
                mean = self._means[part] @ source
                mean += self._offset[rows]
                mean -= source[rows]
                mean *= step
                np.add(source[rows], mean, out=out[rows])
                if last == len(self._steps):
                    self._limit.apply(out, rows)

            in_threads(work, range(len(self._rows)))
            moved = out
        return moved


class _Solid:
    """Which voxels lie on, or one voxel away from, a part of their label (or of the background)
    that holds a cube of three voxels a side."""

    def __init__(self, labels: np.ndarray) -> None:
        value = labels.astype(np.int32) + 1
        lowest, highest = (f(value, 3, mode="nearest") for f in (minimum_filter, maximum_filter))
        middle = lowest == highest  # the middle of such a cube
        # Of the cubes within two voxels the one with the highest and the one with the lowest
        # label are known. A third one between them is missed; its voxels stay protected.
        self._highest = maximum_filter(np.where(middle, value, 0), 5, mode="nearest")
        most = np.iinfo(np.int32).max
        self._lowest = minimum_filter(np.where(middle, value, most), 5, mode="nearest")

    def holds(self, voxel: np.ndarray, own: np.ndarray) -> np.ndarray:
        inside = np.all((voxel >= 0) & (voxel < self._highest.shape), axis=1)
        out = np.zeros(len(voxel), dtype=bool)
        at = tuple(voxel[inside].T)
        value = own[inside].astype(np.int32) + 1
        out[inside] = (self._highest[at] == value) | (self._lowest[at] == value)
        return out


def _wall_distance_mm(
    net: SurfaceNet,
    labels: np.ndarray,
    linear: np.ndarray,
    stop_mm: float,
    solid: _Solid | None = None,
) -> np.ndarray:
    """Per corner: the shortest way through one label, straight from a face at that corner.

    Walks along the grid axis of each face, into the structure and away from it,
    until the label changes or ``stop_mm`` is passed. Leaving the scan does not
    count as a change: what lies there is unknown. Faces of a voxel that ``solid`` holds are
    left out.
    """
    spacing = np.linalg.norm(linear, axis=0)
    shape = np.array(labels.shape)
    padded = shape + 2
    inside, outside = (np.stack(np.unravel_index(v, padded), 1) - 1 for v in net.voxels.T)
    step = outside - inside
    voxel = np.abs(step) @ spacing
    found = np.full(len(step), np.inf)
    for origin, direction, own in (
        (inside, -step, net.labels[:, 0]),
        (outside, step, net.labels[:, 1]),
    ):
        going = np.arange(len(step))
        if solid is not None:
            going = going[~solid.holds(origin, own)]
        at = origin[going]
        for n in range(1, int(np.ceil(stop_mm / spacing.min())) + 1):
            at = at + direction[going]
            keep = np.all((at >= 0) & (at < shape), axis=1) & (n * voxel[going] < stop_mm)
            going, at = going[keep], at[keep]
            if not len(going):
                break
            ended = labels[tuple(at.T)] != own[going]
            hit = going[ended]
            found[hit] = np.minimum(found[hit], n * voxel[hit])
            going, at = going[~ended], at[~ended]
    nearest = np.full(len(net.corners), np.inf)
    np.minimum.at(nearest, net.quads.ravel(), np.repeat(found, 4))
    return nearest


class _VolumeKeeper:
    """Volumes per structure, and the uniform shift of a surface that restores them.

    Points are in millimetres along the grid axes; on a sheared grid volumes there
    differ from true ones by one factor, which cancels.
    """

    def __init__(self, net: SurfaceNet, start: np.ndarray, target: np.ndarray | None) -> None:
        self._quads, self._labels = net.quads, net.labels
        self._count = int(net.labels.max()) + 1
        self._centre = start.mean(axis=0)
        self._start = self._measure(start)[0]
        self._target = self._start.copy() if target is None else target.astype(np.float64)
        self._target[0] = 1.0  # the background has no volume of its own

    def _measure(self, points: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Volume and area per label, and the area vector of each quad (first label inside)."""
        # Parts of a fixed size: sums must not depend on the number of threads.
        cut = np.linspace(0, len(self._quads), len(self._quads) // 200_000 + 2).astype(int)

        def part(ends) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
            rows = slice(int(ends[0]), int(ends[1]))
            a, b, c, d = (points[self._quads[rows, n]] for n in range(4))
            vector = 0.5 * np.cross(c - a, d - b)
            flux = np.einsum("ij,ij->i", (a + b + c + d) / 4 - self._centre, vector) / 3
            size = np.sqrt(np.einsum("ij,ij->i", vector, vector))
            first, second = self._labels[rows].T
            k = self._count
            volume = np.bincount(first, flux, k) - np.bincount(second, flux, k)
            area = np.bincount(first, size, k) + np.bincount(second, size, k)
            return volume, area, vector

        parts = in_threads(part, pairwise(cut))
        volume, area = (sum(p[k] for p in parts) for k in (0, 1))
        return volume, area, np.concatenate([p[2] for p in parts])

    def correction(self, points: np.ndarray) -> np.ndarray:
        volume, area, vector = self._measure(points)
        shift = (self._target - volume) / np.maximum(area, 1e-12)
        shift[0] = 0.0  # the background keeps no volume
        push = shift[self._labels[:, 0]] - shift[self._labels[:, 1]]
        size = np.sqrt(np.einsum("ij,ij->i", vector, vector))
        corners, n = self._quads.ravel(), len(points)
        columns = [vector[:, 0] * push, vector[:, 1] * push, vector[:, 2] * push, size]
        x, y, z, weight = in_threads(
            lambda value: np.bincount(corners, np.repeat(value, 4), n), columns
        )
        return (np.stack([x, y, z], axis=1) / np.maximum(weight, 1e-12)[:, None]).astype(np.float32)

    def give_up_where_lost(self, start: np.ndarray, moved: np.ndarray) -> np.ndarray:
        """Halve, and at last cancel, the smoothing of structures that lost their volume."""
        unsmoothed = np.abs(self._start / self._target - 1)
        for factor in (0.5, 0.5, 0.5, 0.0):
            change = np.abs(self._measure(start + moved)[0] / self._target - 1)
            lost = (change > _VOLUME_LIMIT) & (change > unsmoothed)
            lost[0] = False
            if not lost.any():
                break
            at = np.unique(self._quads[lost[self._labels].any(axis=1)])
            moved[at] *= np.float32(factor)
        return moved
