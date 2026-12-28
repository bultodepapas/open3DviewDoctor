# SPDX-License-Identifier: GPL-3.0-or-later
"""What each operation of ``operations.json`` does. numpy only; Blender's two are in ``blender.py``.

An operation takes the ``Piece`` it works on and returns new points and triangles. It reads the
label map of the structure on the scan's own grid, slice axis last, and nothing else.
"""

from __future__ import annotations

import heapq
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import infer, meshes, reference

CATALOGUE = json.loads((Path(__file__).with_name("operations.json")).read_text("utf-8"))[
    "operations"
]
FAR = 1e4
#: A reference that stays further than this from the outlines, on average, is not the right one.
MISFIT_MM = 2.5
#: A mirror image or a neighbour that stays further than this from the structure's own surface, on
#: average over what the two share, says nothing about what is missing. ``trasluz.modeler.rules`` has
#: the same limits and applies them again.
UNLIKE_MM = {"symmetry": 1.0, "neighbour": 1.5}


class Refused(ValueError):
    """The operation cannot be done on this structure. The text is shown to the agent."""


@dataclass
class Piece:
    """One part of one structure, with the scan's evidence about it."""

    points: np.ndarray
    triangles: np.ndarray
    measured_points: np.ndarray
    measured_triangles: np.ndarray
    mask: np.ndarray
    outline: np.ndarray
    """Signed distance to the outline on each slice, mm, positive inside; -1e4: no outline."""
    affine: np.ndarray
    """Index (row, column, slice) of the box to LPS mm."""
    pixel_mm: float
    scan_ends: tuple[int, int]
    edge_shift: np.ndarray | None = None
    """How far the image's own edge lies outside the outline, on each slice, in mm; None: not known.
    Made by the host from the images. It holds distances and no picture."""
    shape: reference.Shape | None = None
    """The reference shape for this kind of structure, if there is one."""
    room: infer.Room | None = None
    """Where a part that the outlines do not hold may lie."""
    neighbours: dict | None = None
    """"above", "below": points and triangles of the measured surface of the next one."""
    paired: bool = False
    """The structure is the left or the right one of a pair, so it has no mid-plane of its own."""
    facts: dict | None = None
    """What the last operation says about its result, for the host's record."""

    def sharpened(self, share):
        """The outline field with its zero line moved towards the image's edges."""
        if not share:
            return self.outline
        if self.edge_shift is None:
            raise Refused("no image was read for this structure, so there are no edges to move to")
        return self.outline + share * self.edge_shift

    @property
    def spacing(self):
        return np.linalg.norm(self.affine[:3, :3], axis=0)

    @property
    def interval_mm(self):
        return float(self.spacing[2])

    def to_mm(self, index):
        return index @ self.affine[:3, :3].T + self.affine[:3, 3]

    def to_index(self, points):
        back = np.linalg.inv(self.affine)
        return points @ back[:3, :3].T + back[:3, 3]

    def oriented(self, points, triangles):
        return points, meshes.outward(points, triangles)


def check_parameters(name, given):
    """The parameters with defaults filled in. Raises ``Refused`` for anything out of range."""
    if name not in CATALOGUE:
        raise Refused(f"there is no operation {name!r}")
    known = CATALOGUE[name]["parameters"]
    for key in given:
        if key not in known:
            raise Refused(f"{name} has no parameter {key!r}")
    out = {}
    for key, rule in known.items():
        value = given.get(key, rule["default"])
        if rule["type"] == "choice":
            ok = value in rule["of"]
        else:
            kinds = int if rule["type"] == "integer" else (int, float)
            ok = isinstance(value, kinds) and not isinstance(value, bool)
            ok = ok and rule["low"] <= value <= rule["high"]
        if not ok:
            raise Refused(f"{name}: {key} is out of range")
        out[key] = value
    return out


# -- surface operations --------------------------------------------------------------


def reset(piece):
    return piece.measured_points.copy(), piece.measured_triangles.copy()


def _taubin(piece, steps, limit):
    """Bounded Taubin steps. ``limit`` is the most each point may move, in mm."""
    start, end = meshes.edges(piece.triangles)
    count = np.bincount(start, minlength=len(piece.points))
    origin, points = piece.points, piece.points.copy()
    limit = np.broadcast_to(limit, len(points))[:, None]
    for _ in range(steps):
        for weight in (0.5, -0.52):
            points += weight * (meshes.neighbour_mean(points, start, end, count) - points)
            move = points - origin
            size = np.linalg.norm(move, axis=1, keepdims=True)
            points = origin + move * np.minimum(1, limit / np.maximum(size, 1e-12))
    return points, piece.triangles


def smooth(piece, steps, limit_px):
    return _taubin(piece, steps, limit_px * piece.pixel_mm)


def _between(piece, points):
    """0 on a slice of the scan, 1 halfway between two."""
    z = piece.to_index(points)[:, 2]
    return 2 * np.abs(z - np.rint(z))


def fair(piece, steps, at_slice_px, between):
    share = _between(piece, piece.points)
    limit = (1 - share) * at_slice_px * piece.pixel_mm + share * between * piece.interval_mm
    return _taubin(piece, steps, limit)


def restore_volume(piece, limit_px):
    voxel = abs(np.linalg.det(piece.affine[:3, :3]))
    wanted = float(piece.mask.sum()) * voxel
    normal, _ = meshes.normals(piece.points, piece.triangles)
    low, high = -limit_px * piece.pixel_mm, limit_px * piece.pixel_mm
    for _ in range(40):
        middle = (low + high) / 2
        if meshes.signed_volume(piece.points + middle * normal, piece.triangles) < wanted:
            low = middle
        else:
            high = middle
    return piece.points + (low + high) / 2 * normal, piece.triangles


def drop_specks(piece, below_voxels):
    voxel = abs(np.linalg.det(piece.affine[:3, :3]))
    of = meshes.shells(piece.points, piece.triangles)
    p = piece.points - piece.points.mean(axis=0)
    a, b, c = (p[piece.triangles[:, n]] for n in range(3))
    size = np.abs(np.bincount(of, np.einsum("ij,ij->i", a, np.cross(b, c)) / 6))
    keep = size >= below_voxels * voxel
    if not keep.any():
        raise Refused("every piece is that small")
    return meshes.compact(piece.points, piece.triangles[keep[of]])


# -- a new surface from the outlines ---------------------------------------------------


def blur(field, sigma, axes=(0, 1)):
    """Gaussian blur along some axes. ``sigma`` in cells."""
    if sigma <= 0:
        return field
    reach = max(int(np.ceil(3 * sigma)), 1)
    x = np.arange(-reach, reach + 1)
    w = np.exp(-(x**2) / (2 * sigma**2))
    w /= w.sum()
    for axis in axes:
        n = field.shape[axis]
        out = np.zeros_like(field)
        for shift, weight in zip(x, w, strict=True):
            out += weight * np.take(field, np.clip(np.arange(n) + shift, 0, n - 1), axis=axis)
        field = out
    return field


def bilinear(image, rows, cols):
    n, m = image.shape
    r, c = np.clip(rows, 0, n - 1.001), np.clip(cols, 0, m - 1.001)
    i, j = r.astype(int), c.astype(int)
    u, v = r - i, c - j
    return (1 - u) * ((1 - v) * image[i, j] + v * image[i, j + 1]) + u * (
        (1 - v) * image[i + 1, j] + v * image[i + 1, j + 1]
    )


def displacement(a, b, pitch, limit, rounds=80):
    """A smooth sideways motion that takes outline field ``a`` to ``b``, in cells, bounded in mm."""
    grid = np.stack(np.meshgrid(*map(np.arange, a.shape), indexing="ij")).astype(float)
    move = np.zeros((2, *a.shape))
    scale = np.array(pitch).reshape(2, 1, 1)
    for n in range(rounds):
        sigma = max(6.0 * (1 - n / rounds), 2.0)
        warped = bilinear(b, *(grid + move))
        slope = np.stack(np.gradient(warped, *pitch))
        error = warped - a
        push = -error * slope / ((slope**2).sum(axis=0) + 0.25)
        move = move + np.clip(push, -limit / 4, limit / 4) / scale
        move = np.stack([blur(m, sigma) for m in move])
        size = np.sqrt(((move * scale) ** 2).sum(axis=0))
        move *= np.minimum(1, limit / np.maximum(size, 1e-9))
    return move


def rebuilt_field(piece, *, reach, curve, follow, outline_smooth_px, between_smooth_px, swell,
                  step_mm, edges=0.0):
    """The interpolated distance field and the matrix from its index to that of the box."""
    gap = piece.interval_mm
    limit = reach * gap
    pitch = piece.spacing[:2]
    clipped = np.clip(piece.sharpened(edges), -limit, limit).astype(np.float64)
    shown = np.flatnonzero(piece.mask.any(axis=(0, 1)))
    if not len(shown):
        raise Refused("the label map holds no voxel of this structure")
    if outline_smooth_px:
        for k in shown:
            clipped[:, :, k] = blur(clipped[:, :, k], outline_smooth_px)
    count = max(int(np.ceil(gap / step_mm)), 1)
    count += 1 - count % 2
    first, last = piece.scan_ends
    low, high = max(shown[0] - 1, first), min(shown[-1] + 1, last)
    layers, places = [], []
    grid = np.stack(np.meshgrid(*map(np.arange, clipped.shape[:2]), indexing="ij")).astype(float)
    ways = {}
    for number in range((high - low + 1) * count):
        z = low + (number + 0.5) / count - 0.5
        k = int(np.floor(z + 1e-9))
        t = float(z - k)
        a_at, b_at = np.clip([k, k + 1], low, high)
        a, b = clipped[:, :, a_at], clipped[:, :, b_at]
        straight = (1 - t) * a + t * b
        value = straight
        if curve and a_at != b_at:
            before = clipped[:, :, max(k - 1, low)]
            after = clipped[:, :, min(k + 2, high)]
            bent = 0.5 * (
                2 * a + (b - before) * t + (2 * before - 5 * a + 4 * b - after) * t**2
                + (3 * a - before - 3 * b + after) * t**3
            )
            value = straight + curve * (bent - straight)
        both = a_at != b_at and piece.mask[:, :, a_at].any() and piece.mask[:, :, b_at].any()
        if follow and both and 0 < t < 1:
            if k not in ways:
                ways[k] = displacement(a, b, pitch, follow * gap)
            move = ways[k]
            along = (1 - t) * bilinear(a, *(grid - t * move)) + t * bilinear(
                b, *(grid + (1 - t) * move)
            )
            value = along + (value - straight)
        middle = 4 * t * (1 - t) if a_at != b_at else 0.0
        if between_smooth_px:
            value = blur(value, between_smooth_px * middle)
        layers.append(value + swell * gap * middle)
        places.append(z)
    field = np.stack(layers, axis=2)
    # One layer more at each end, so that the surface closes there: at the outer face of the scan
    # when the scan ends, otherwise just past the last layer.
    field = np.concatenate([-field[:, :, :1], field, -field[:, :, -1:]], axis=2)
    field[:, :, 0] = np.minimum(field[:, :, 0], -1e-3)
    field[:, :, -1] = np.minimum(field[:, :, -1], -1e-3)
    to_box = np.eye(4)
    to_box[2, 2] = 1 / count
    to_box[2, 3] = places[0] - 1 / count
    return field, to_box


def rebuild(piece, **parameters):
    field, to_box = rebuilt_field(piece, **parameters)
    index, triangles = meshes.surface_of(field)
    index = index @ to_box[:3, :3].T + to_box[:3, 3]
    return piece.oriented(piece.to_mm(index), triangles)


def sharpen(piece, share, limit_px):
    """Move the surface towards the image's edges, as far as they are known on the slices."""
    if piece.edge_shift is None:
        raise Refused("no image was read for this structure, so there are no edges to move to")
    index = piece.to_index(piece.points)
    last = piece.mask.shape[2] - 1
    low = np.clip(np.floor(index[:, 2]), 0, last).astype(int)
    high = np.minimum(low + 1, last)
    t = np.clip(index[:, 2] - low, 0, 1)
    shown = piece.mask.any(axis=(0, 1))
    move, trust = np.zeros(len(index)), np.zeros(len(index))
    for k, weight in ((low, 1 - t), (high, t)):
        for n in np.unique(k[shown[k]]):
            some = k == n
            move[some] += weight[some] * bilinear(piece.edge_shift[:, :, n], *index[some, :2].T)
            trust[some] += weight[some]
    normal, _ = meshes.normals(piece.points, piece.triangles)
    # The edge was read within the slice, so only the part of the surface that stands on it moves.
    across = piece.affine[:3, 2] / piece.interval_mm
    upright = np.sqrt(np.maximum(1 - (normal @ across) ** 2, 0))
    move = np.where(trust > 0, move, 0) * upright * share
    limit = limit_px * piece.pixel_mm
    return piece.points + np.clip(move, -limit, limit)[:, None] * normal, piece.triangles


# -- back to what the slices show --------------------------------------------------------


def _on_slice(piece, index, k):
    """Signed distance in mm to the outline of slice ``k`` (one per place), positive inside."""
    size = np.array(piece.mask.shape)
    at = np.clip(index[:, :2], 0, size[:2] - 1.001)
    i, j = at.astype(int).T
    u, v = (at - at.astype(int)).T
    k = np.clip(k, 0, size[2] - 1).astype(int)
    o = piece.outline
    value = (1 - u) * ((1 - v) * o[i, j, k] + v * o[i, j + 1, k]) + u * (
        (1 - v) * o[i + 1, j, k] + v * o[i + 1, j + 1, k]
    )
    return value - np.linalg.norm((at - index[:, :2]) * piece.spacing[:2], axis=1)


def _against_slices(piece, points):
    """Per point, in mm: how far outside both neighbouring outlines, how deep inside both, and the
    slice whose outline is the closer one. As ``Evidence.distance_to_evidence`` of the checks."""
    index = piece.to_index(points)
    slack = min(0.5, piece.pixel_mm / piece.interval_mm)
    out, deep = np.full(len(points), np.inf), np.full(len(points), np.inf)
    of = np.zeros(len(points), dtype=int)
    for shift in (0.0, -slack, slack):
        z = index[:, 2] + shift
        exact = np.abs(z - np.rint(z)) < 1e-6
        low = np.where(exact, np.rint(z), np.floor(z)).astype(int)
        high = np.where(exact, low, low + 1)
        a, b = _on_slice(piece, index, low), _on_slice(piece, index, high)
        o, d = np.maximum(-np.maximum(a, b), 0), np.maximum(np.minimum(a, b), 0)
        better = np.maximum(o, d) < np.maximum(out, deep)
        closer = np.where((a >= b) == (o > 0), low, high)
        out, deep, of = np.where(better, o, out), np.where(better, d, deep), np.where(better, closer, of)
    return out, deep, of


def _inwards(piece, points, k):
    """Unit vectors in LPS, within the slice, along which the distance to the outline of slice ``k``
    grows fastest."""
    index = piece.to_index(points)
    slope = np.empty((len(points), 2))
    for axis in range(2):
        away = np.zeros(3)
        away[axis] = 0.5
        rise = _on_slice(piece, index + away, k) - _on_slice(piece, index - away, k)
        slope[:, axis] = rise / piece.spacing[axis]
    way = slope @ (piece.affine[:3, :2] / piece.spacing[:2]).T
    return way / np.maximum(np.linalg.norm(way, axis=1, keepdims=True), 1e-9)


def pull_back(piece, beyond_px, limit_px, side, rounds=12):
    """Only the points that lie further than ``beyond_px`` from what the slices show move."""
    beyond, most = beyond_px * piece.pixel_mm, limit_px * piece.pixel_mm
    held = np.argwhere(piece.mask)
    held = piece.to_mm(held[_rim(held)].astype(float))
    points = piece.points.copy()
    for _ in range(rounds):
        out, deep, of = _against_slices(piece, points)
        step = np.zeros_like(points)
        some = np.flatnonzero(out > beyond + 1e-6) if side != "inside" else np.zeros(0, int)
        if len(some):
            near = held[reference._nearest(points[some], held)] - points[some]
            far = np.linalg.norm(near, axis=1)
            straight = far < out[some]  # a voxel of a further slice is closer than any outline
            way = _inwards(piece, points[some], of[some])
            way[straight] = near[straight] / far[straight, None]
            step[some] = (np.minimum(out[some], far) - beyond).clip(0)[:, None] * way
        some = np.flatnonzero(deep > beyond + 1e-6) if side != "outside" else np.zeros(0, int)
        if len(some):
            step[some] = -(deep[some] - beyond)[:, None] * _inwards(piece, points[some], of[some])
        if not step.any():
            break
        move = points + step - piece.points
        size = np.linalg.norm(move, axis=1, keepdims=True)
        points = piece.points + move * np.minimum(1, most / np.maximum(size, 1e-12))
    return points, piece.triangles


def _distance(mask, pitch, reach):
    """Distance in mm from every cell to the nearest one of the mask, at most ``reach``."""
    out = np.where(mask, 0.0, np.inf)
    for axis in range(3):
        old, new = np.moveaxis(out, axis, 0), np.moveaxis(out.copy(), axis, 0)
        for n in range(1, min(int(np.ceil(reach / pitch[axis])), len(old) - 1) + 1):
            more = (n * pitch[axis]) ** 2
            new[n:] = np.minimum(new[n:], old[:-n] + more)
            new[:-n] = np.minimum(new[:-n], old[n:] + more)
        out = np.moveaxis(new, 0, axis)
    return np.minimum(np.sqrt(out), reach)


def _least(cells, stops, over, pairs=20_000):
    """For each cell the smallest of "distance to a stop minus its ``over``", and which stop that is.

    Exact. The cells are halved again and again, and each half keeps only the stops that can still
    win there: seen from its middle, none that is worse than the best by more than its own width.
    """
    out, which = np.empty(len(cells), dtype=np.float32), np.empty(len(cells), dtype=np.int64)
    centre = cells.mean(axis=0) if len(cells) else 0.0
    a, b = (cells - centre).astype(np.float32), (stops - centre).astype(np.float32)
    over = np.broadcast_to(np.asarray(over, dtype=np.float32), len(b))
    todo = [(np.arange(len(a)), np.arange(len(b)))]
    while todo:
        mine, theirs = todo.pop()
        if not len(mine):
            continue
        some = a[mine]
        low, high = some.min(axis=0), some.max(axis=0)
        middle, wide = (low + high) / 2, float(np.linalg.norm(high - low))
        off = np.sqrt(((b[theirs] - middle) ** 2).sum(axis=1)) - over[theirs]
        theirs = theirs[off <= off.min() + wide + 1e-3]
        if len(mine) > 16 and len(mine) * len(theirs) > pairs:
            axis = int(np.argmax(high - low))
            order = np.argsort(some[:, axis])
            half = len(mine) // 2
            todo += [(mine[order[:half]], theirs), (mine[order[half:]], theirs)]
            continue
        for start in range(0, len(mine), 256):
            part = mine[start : start + 256]
            d = np.sqrt(((a[part][:, None] - b[theirs][None]) ** 2).sum(axis=2)) - over[theirs]
            best = d.argmin(axis=1)
            out[part], which[part] = d[np.arange(len(part)), best], theirs[best]
    return out, which


def _may_be_filled(piece, places, z, limit, on_slices):
    """How far inside the outlines, in mm, each cell of the layers at heights ``z`` lies: positive
    where it may be filled. ``places``: rows and columns of the box, which may lie outside it."""
    top = np.array(piece.mask.shape) - 1
    rows, cols = (np.clip(p, 0, n) for p, n in zip(places, top, strict=False))
    outline = np.full((len(rows), len(cols), top[2] + 1), -FAR)
    inner = [(p >= 0) & (p <= n) for p, n in zip(places, top, strict=False)]
    held = np.ix_(*inner)
    outline[held] = piece.outline[np.ix_(rows[inner[0]], cols[inner[1]])]

    def on(k):
        return outline[:, :, k] if 0 <= k <= top[2] else np.full(outline.shape[:2], -FAR)

    slack = min(0.5, piece.pixel_mm / piece.interval_mm)
    layers = []
    for height in z:
        beside = {int(np.floor(height + s + 1e-9)) + n for s in (0, -slack, slack) for n in (0, 1)}
        if abs(height - np.rint(height)) < 1e-6:
            beside = {int(np.rint(height)) + n for n in (-1, 0, 1)}
        value = np.max([on(k) for k in sorted(beside)], axis=0)
        low = int(np.floor(height + 1e-9))
        for k in (low, low + 1):
            # What a slice shows open stays open up to halfway to the next one, and closes soon after.
            own = on(k) + 4 * max(abs(height - k) - 0.5, 0) * piece.interval_mm
            if on_slices == "close":
                own = np.maximum(own, np.minimum(on(k - 1), on(k + 1)))
            value = np.minimum(value, own)
        layers.append(value + limit)
    return np.stack(layers, axis=2)


def close_notches(piece, width_mm, limit_px, on_slices):
    """Holes and notches of the surface are filled as far as the outlines allow it.

    A ball of radius ``width_mm`` is rolled over the surface: what it cannot reach is a hole or a
    notch. The flat steps between slices are such places too, but shallow, and are left alone.
    """
    gap = piece.interval_mm
    count = max(int(np.ceil(gap / max(piece.spacing[:2].max(), 0.8))), 1)
    pitch = np.array([*piece.spacing[:2], gap / count])
    index = piece.to_index(piece.points) * [1, 1, count]
    more = np.ceil(width_mm / pitch).astype(int) + 3
    low = np.floor(index.min(axis=0)).astype(int) - more
    shape = tuple(np.ceil(index.max(axis=0)).astype(int) + more - low + 1)
    if np.prod(shape) > 30_000_000:
        raise Refused("the structure is too large for this operation")
    turned = np.linalg.det(piece.affine[:3, :3]) < 0
    have = reference._inside(index - low, piece.triangles[:, ::-1] if turned else piece.triangles, shape)

    coarse = float(pitch.max())
    away = _distance(have, pitch, width_mm + 2 * coarse)
    closed = _distance(away > width_mm, pitch, width_mm + 2 * coarse) - width_mm
    places = [low[n] + np.arange(shape[n]) for n in range(2)]
    limit = limit_px * piece.pixel_mm
    may = _may_be_filled(piece, places, (low[2] + np.arange(shape[2])) / count, limit, on_slices)
    deep = 0.75 * piece.pixel_mm
    hollow = np.argwhere((closed > 0) & (away > deep))
    if not len(hollow):
        raise Refused(f"the surface has no hole or notch narrower than {width_mm:g} mm")

    def in_mm(cells):
        return piece.to_mm((cells + low) / [1, 1, count])

    if piece.room is not None:  # other structures, and the edge of the images
        near = np.argwhere((closed > 0) & ~have)
        left = piece.room.left(in_mm(near)) + infer.CLEAR_MM
        may[tuple(near.T)] = np.minimum(may[tuple(near.T)], left)
    heart = np.zeros(shape, dtype=bool)
    heart[tuple(hollow.T)] = may[tuple(hollow.T)] > 0
    if not heart.any():
        raise Refused(
            "the slices themselves show the place open, or another structure lies there: "
            "nothing can be filled within the outlines"
        )
    grown = width_mm + coarse - _distance(heart, pitch, width_mm + 2 * coarse)
    # The ball was rolled over whole cells. Where something is filled, it is rolled over the surface.
    # Cells well inside the structure stay so, whatever is filled beside them.
    rest = _distance(~have, pitch, 2.5 * coarse)
    cells = np.argwhere((grown > 0) & (closed > -2 * coarse) & (rest < 2 * coarse))
    # The nearest place of the ball's centre is always one where the ball touches the surface. From
    # cell to cell the surface is known to half a cell, so the shell is two cells thick.
    ring = (away >= width_mm) & (away < width_mm + 2 * coarse)
    lo, hi = cells.min(axis=0) - more, cells.max(axis=0) + more
    stops = np.argwhere(ring)
    stops = stops[((stops >= lo) & (stops <= hi)).all(axis=1)]
    stops = in_mm(stops)
    nearest = _least(stops, piece.points, 0.0)[1]
    over = reference.distance_to(stops, piece.points, piece.triangles, nearest) - width_mm
    free = (over >= 0) & (over <= 1.25 * coarse)
    closed = np.full(shape, -coarse)
    # How deep a cell lies in the shadow of the ball: the distance to the nearest place of its centre.
    closed[tuple(cells.T)] = _least(in_mm(cells), stops[free], over[free])[0] - width_mm
    filler = np.minimum(np.minimum(closed, may), grown)

    # The surface itself, as its distance in the cells beside it.
    value = np.where(have, rest, -np.minimum(away, 2.5 * coarse))
    beside = np.argwhere(np.where(have, rest, away) <= 2 * coarse)
    spots = in_mm(beside)
    nearest = _least(spots, piece.points, 0.0)[1]
    d = reference.distance_to(spots, piece.points, piece.triangles, nearest)
    value[tuple(beside.T)] = np.where(have[tuple(beside.T)], d, -d)
    try:
        points, triangles = meshes.surface_of(np.maximum(value, filler))
    except ValueError as error:
        raise Refused(str(error)) from None
    return piece.oriented(in_mm(points), triangles)


# -- a surface guided by a reference shape ----------------------------------------------


def _needs_shape(piece):
    if piece.shape is None:
        raise Refused("there is no reference shape for this kind of structure")


def _fitted(piece, modes, edges):
    _needs_shape(piece)
    outline = piece.sharpened(edges)
    try:
        return outline, reference.fit(piece, outline, piece.shape, modes=modes)
    except (ValueError, np.linalg.LinAlgError) as error:
        raise Refused(str(error)) from None


def fit_reference(piece, modes, reach, share, tolerance_mm, outline_smooth_px, step_mm, edges,
                  cap_px=0.0, bent_mm=0.0):
    outline, found = _fitted(piece, modes, edges)
    if found.misfit_mm > MISFIT_MM:
        raise Refused(f"the reference shape does not fit: {found.misfit_mm:.1f} mm from the outlines")
    if outline_smooth_px:
        outline = outline.copy()
        for k in np.flatnonzero(piece.mask.any(axis=(0, 1))):
            limit = 2 * piece.interval_mm
            outline[:, :, k] = blur(np.clip(outline[:, :, k], -limit, limit), outline_smooth_px)
    field, to_box = reference.guided_field(
        piece, outline, found.points, piece.shape.triangles,
        limit=reach * piece.interval_mm, share=share, tolerance=tolerance_mm, step_mm=step_mm,
        cap=cap_px * piece.pixel_mm or None, bent=found.bent if bent_mm else None, bent_mm=bent_mm,
    )  # fmt: skip
    index, triangles = meshes.surface_of(field)
    index = index @ to_box[:3, :3].T + to_box[:3, 3]
    return piece.oriented(piece.to_mm(index), triangles)


# -- parts built from measured features -----------------------------------------------


def _pieces(mask):
    """Connected pieces of a mask, largest first, as index arrays."""
    left = {tuple(v) for v in np.argwhere(mask)}
    steps = [
        (i, j, k) for i in (-1, 0, 1) for j in (-1, 0, 1) for k in (-1, 0, 1) if (i, j, k) != (0, 0, 0)
    ]
    out = []
    while left:
        front = [left.pop()]
        found = list(front)
        while front:
            i, j, k = front.pop()
            for a, b, c in steps:
                v = (i + a, j + b, k + c)
                if v in left:
                    left.remove(v)
                    front.append(v)
                    found.append(v)
        out.append(np.array(found))
    return sorted(out, key=len, reverse=True)


def _along(voxels, spacing, start):
    """Path length in mm from ``start`` to every voxel, through the piece."""
    number = {tuple(v): n for n, v in enumerate(voxels)}
    far = np.full(len(voxels), np.inf)
    far[start] = 0
    heap = [(0.0, start)]
    steps = [
        ((i, j, k), float(np.linalg.norm(np.array([i, j, k]) * spacing)))
        for i in (-1, 0, 1) for j in (-1, 0, 1) for k in (-1, 0, 1) if (i, j, k) != (0, 0, 0)
    ]  # fmt: skip
    while heap:
        d, n = heapq.heappop(heap)
        if d > far[n]:
            continue
        i, j, k = voxels[n]
        for (a, b, c), size in steps:
            m = number.get((i + a, j + b, k + c))
            if m is not None and d + size < far[m]:
                far[m] = d + size
                heapq.heappush(heap, (d + size, m))
    return far


def centre_line(piece, voxels):
    """Points in mm along one piece, with the radius of a disc of the measured cross-section."""
    spacing = piece.spacing
    if len(voxels) > 60_000:
        raise Refused("the structure is too large to be treated as a tube")
    one = int(np.argmax(_along(voxels, spacing, 0)))
    d = _along(voxels, spacing, one)
    bins = max(int(d.max() / max(1.5 * spacing.max(), 2 * piece.pixel_mm)), 2)
    at = np.minimum((d / (d.max() + 1e-9) * bins).astype(int), bins - 1)
    used = [n for n in range(bins) if (at == n).any()]
    placed = piece.to_mm(voxels.astype(float))
    line = np.stack([placed[at == n].mean(axis=0) for n in used])
    size = np.array([(at == n).sum() for n in used]) * abs(np.linalg.det(piece.affine[:3, :3]))
    length = np.linalg.norm(np.diff(line, axis=0), axis=1)
    cell = np.concatenate([[length[0]], (length[1:] + length[:-1]) / 2, [length[-1]]])
    # Slices fall unevenly into the bins, so volume and length are each averaged over neighbours.
    size, cell = (np.convolve(np.pad(v, 2, "edge"), np.ones(5) / 5, "valid") for v in (size, cell))
    radius = np.sqrt(size / np.maximum(cell, 1e-6) / np.pi)
    # Distances are counted from one corner of an end, so the first and the last bin are slanted.
    # The ends follow from the bins next to them and from how far the voxels reach.
    ends = placed[at == used[0]], placed[at == used[-1]]
    if len(line) >= 5:
        line, radius = line[1:-1], radius[1:-1]
    out = [line, radius]
    far = min(3, len(line) - 1)
    for n, (end, inner) in enumerate(((0, far), (-1, -1 - far))):
        way = line[end] - line[inner]
        way = way / np.linalg.norm(way)
        half = 0.5 * np.abs(way @ piece.affine[:3, :3]).max()  # a voxel reaches past its centre
        reach = max(float(((ends[n] - line[end]) @ way).max()) + half, 1e-3)
        out[0] = np.insert(out[0], 0 if n == 0 else len(out[0]), line[end] + reach * way, axis=0)
        out[1] = np.insert(out[1], 0 if n == 0 else len(out[1]), radius[end])
    return out[0], out[1]


def tube_mesh(line, radius, sides):
    """A closed tube through ``line`` with flat ends."""
    direction = np.gradient(line, axis=0)
    direction /= np.linalg.norm(direction, axis=1, keepdims=True)
    side = np.eye(3)[np.argmin(np.abs(direction[0]))]
    rings = []
    turn = np.arange(sides) * 2 * np.pi / sides
    for p, d, r in zip(line, direction, radius, strict=True):
        side = side - (side @ d) * d  # carried along the line, so that the tube does not twist
        side /= np.linalg.norm(side)
        up = np.cross(d, side)
        rings.append(p + r * (np.cos(turn)[:, None] * side + np.sin(turn)[:, None] * up))
    points = np.concatenate([*rings, line[:1], line[-1:]])
    n, triangles = len(line), []
    j = np.arange(sides)
    k = (j + 1) % sides
    for i in range(n - 1):
        a, b = i * sides, (i + 1) * sides
        triangles += [np.column_stack([a + j, a + k, b + k]), np.column_stack([a + j, b + k, b + j])]
    triangles.append(np.column_stack([np.full(sides, n * sides), k, j]))
    last = (n - 1) * sides
    triangles.append(np.column_stack([np.full(sides, n * sides + 1), last + j, last + k]))
    return points, np.concatenate(triangles)


def _resample(line, radius, step):
    length = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))])
    at = np.linspace(0, length[-1], max(int(length[-1] / step), 3) + 1)
    return (
        np.stack([np.interp(at, length, line[:, c]) for c in range(3)], axis=1),
        np.interp(at, length, radius),
    )


def tube(piece, smooth, sides):
    parts = [centre_line(piece, v) for v in _pieces(piece.mask) if len(v) >= 8]
    if not parts:
        raise Refused("the structure is too small for a tube")
    line, radius = parts.pop(0)
    while parts:  # join the nearest free end
        gaps = []
        for n, (other, _) in enumerate(parts):
            for mine in (0, -1):
                for theirs in (0, -1):
                    gaps.append((np.linalg.norm(line[mine] - other[theirs]), n, mine, theirs))
        _, n, mine, theirs = min(gaps)
        other, r = parts.pop(n)
        other, r = (other, r) if theirs == 0 else (other[::-1], r[::-1])
        if mine == 0:
            line, radius = line[::-1], radius[::-1]
        line, radius = np.concatenate([line, other]), np.concatenate([radius, r])
    line, radius = _resample(line, radius, max(piece.pixel_mm, 0.5))
    for _ in range(smooth * 4):
        line[1:-1] += 0.5 * ((line[2:] + line[:-2]) / 2 - line[1:-1])
        radius[1:-1] += 0.5 * ((radius[2:] + radius[:-2]) / 2 - radius[1:-1])
    return piece.oriented(*tube_mesh(line, radius, sides))


def _rim(voxels):
    """Which voxels of a piece have a face without a neighbour of the same piece."""
    at = voxels - voxels.min(axis=0) + 1
    held = np.zeros(at.max(axis=0) + 2, dtype=bool)
    held[tuple(at.T)] = True
    inside = np.ones(len(at), dtype=bool)
    for step in np.vstack([np.eye(3, dtype=int), -np.eye(3, dtype=int)]):
        inside &= held[tuple((at + step).T)]
    return np.flatnonzero(~inside)


def _closest(a, b):
    """The two points of ``a`` and ``b`` that lie closest together: (distance, index, index).

    In blocks: all pairs of two bones at once would need more memory than a step may have.
    """
    centre = a.mean(axis=0)
    a, b = a - centre, b - centre
    size = np.einsum("ij,ij->i", b, b)
    found = (np.inf, 0, 0)
    block = max(4_000_000 // len(b), 1)
    for start in range(0, len(a), block):
        some = a[start : start + block]
        d = np.einsum("ij,ij->i", some, some)[:, None] + size - 2 * some @ b.T
        first = int(np.argmax(d.ravel() <= d.min() + 1e-9))  # the first of equal ones
        i, j = divmod(first, len(b))
        far = float(np.linalg.norm(some[i] - b[j]))
        if far < found[0] - 1e-9:
            found = (far, start + i, j)
    return found


def _bent_line(line, radius, ways, room):
    """The straight ``line`` bent so that it leaves each end the way that piece was going. No point
    leaves the straight line by more than ``room`` less its own radius."""
    t = np.linspace(0, 1, len(line))[:, None]
    straight = line[-1] - line[0]
    size = np.linalg.norm(straight)
    first, last = size * ways[0], -size * ways[1]
    curve = (
        (2 * t**3 - 3 * t**2 + 1) * line[0] + (t**3 - 2 * t**2 + t) * first
        + (3 * t**2 - 2 * t**3) * line[-1] + (t**3 - t**2) * last
    )  # fmt: skip
    aside = curve - line
    aside -= (aside @ straight / size**2)[:, None] * straight
    far = np.linalg.norm(aside, axis=1)
    allowed = np.maximum(room - radius, 0)
    return line + aside * np.minimum(1, allowed / np.maximum(far, 1e-9))[:, None]


def bridge(piece, gap, sides, width=0.9, path="straight"):
    parts = [v for v in _pieces(piece.mask) if len(v) >= 8]
    if len(parts) < 2:
        raise Refused("the structure is one piece: there is no gap to bridge")
    placed = [piece.to_mm(v.astype(float)) for v in parts]
    rims = [_rim(v) for v in parts]  # the closest two voxels of two pieces lie on their rims
    ways = []
    for a in range(len(parts)):
        for b in range(a + 1, len(parts)):
            d, i, j = _closest(placed[a][rims[a]], placed[b][rims[b]])
            ways.append((d, a, b, int(rims[a][i]), int(rims[b][j])))
    chosen, group = [], list(range(len(parts)))
    for way in sorted(ways):  # the shortest gaps that connect everything
        a, b = group[way[1]], group[way[2]]
        if a != b:
            chosen.append(way)
            group = [a if g == b else g for g in group]
    if gap > len(chosen):
        raise Refused(f"there are only {len(chosen)} gaps")
    _, a, b, i, j = chosen[gap - 1]
    ends, radii, ways = [], [], []
    for n, at in ((a, i), (b, j)):
        near = np.linalg.norm(placed[n] - placed[n][at], axis=1) <= 1.5 * piece.interval_mm
        k = parts[n][at][2]
        same = near & (parts[n][:, 2] == k)
        ends.append(placed[n][same].mean(axis=0))
        depth = piece.outline[tuple(parts[n][same].T)].max() + piece.spacing[:2].min() / 2
        radii.append(float(depth))
        behind = np.linalg.norm(placed[n] - placed[n][at], axis=1) <= 3 * piece.interval_mm
        ways.append(ends[-1] - placed[n][behind].mean(axis=0))
    line = ends[0] + np.linspace(0, 1, 9)[:, None] * (ends[1] - ends[0])
    # By default slightly thinner than both ends, so that the join never bulges.
    radius = width * np.linspace(radii[0], radii[1], 9)
    if path == "curved":
        across = ends[1] - ends[0]
        across /= max(np.linalg.norm(across), 1e-9)
        for n, on in enumerate((across, -across)):  # a piece that does not point at the gap says nothing
            far = np.linalg.norm(ways[n])
            ways[n] = ways[n] / far if far > 0.5 * piece.pixel_mm and ways[n] @ on > 0 else on
        line = _bent_line(line, radius, ways, max(radii) + 0.5 * piece.pixel_mm)
    return piece.oriented(*tube_mesh(line, radius, sides))


def _continued(piece, end, layers, step_mm):
    """A closed piece from layers that go outwards from the outer face of the scan's end slice."""
    k = piece.scan_ends[0] if end == "first" else piece.scan_ends[1]
    closed = [-np.abs(layers[:, :, :1]) - 1e-3, layers, -np.abs(layers[:, :, -1:]) - 1e-3]
    index, triangles = meshes.surface_of(np.concatenate(closed, axis=2))
    # Layer 1 is the first real one; the cut face lies half an interval past the last slice.
    step = step_mm / piece.interval_mm
    beyond = np.maximum((index[:, 2] - 0.5) * step, 0) + 0.02 / piece.interval_mm
    index[:, 2] = k - 0.5 - beyond if end == "first" else k + 0.5 + beyond
    return piece.oriented(piece.to_mm(index), triangles)


def _cut_face(piece, end):
    k = piece.scan_ends[0] if end == "first" else piece.scan_ends[1]
    if not 0 <= k < piece.mask.shape[2] or not piece.mask[:, :, k].any():
        raise Refused("the structure does not reach that end of the scan")
    return k


def complete(piece, end, length_mm, modes, basis="reference_shape"):
    """What a whole surface laid over the structure has beyond the scan, joined to the cut face."""
    if basis == "reference_shape":
        _needs_shape(piece)
    _cut_face(piece, end)
    outline = piece.outline
    if basis == "symmetry":
        donor, triangles, facts = _from_mirror(piece)
    else:
        outline, found = _fitted(piece, modes, 0.0)
        if found.misfit_mm > MISFIT_MM:
            raise Refused(f"the reference shape does not fit: {found.misfit_mm:.1f} mm from the outlines")
        donor, triangles = found.points, piece.shape.triangles
        facts = {"residual_mm": found.misfit_mm, "scale": found.scale}
    layers, step = reference.continued_field(
        piece, outline, donor, triangles, end=end, length_mm=length_mm,
        limit=reference.BAND, step_mm=max(piece.pixel_mm, 0.8),
    )  # fmt: skip
    if not (layers[:, :, 1:] > 0).any():
        raise Refused("this basis has nothing beyond that end of the scan")
    piece.facts = {k: facts[k] for k in ("residual_mm", "scale", "plane_lean_deg") if k in facts}
    return _continued(piece, end, layers, step)


def ghost(piece, end, length_mm, taper):
    k = _cut_face(piece, end)
    face = np.clip(piece.outline[:, :, k], -FAR, FAR) - 0.3 * piece.pixel_mm
    if not (face > 0).any():
        raise Refused("the cut face is too small")
    layers = max(round(length_mm / max(piece.pixel_mm, 1.0)), 2)
    share = np.linspace(0, taper, layers)
    field = np.stack([face - s * face.max() for s in share], axis=2)
    return _continued(piece, end, field, length_mm / layers)


# -- parts that the outlines do not hold -------------------------------------------------


def _inferred(piece, donor, triangles, which, reach_mm, facts):
    if piece.room is None:
        raise Refused("this step was not told where other structures are")
    try:
        found = infer.missing(piece, donor, triangles, reach_mm=reach_mm)
        size, points, faces = infer.one_of(found, which)
    except ValueError as error:
        raise Refused(str(error)) from None
    said = {k: facts[k] for k in ("residual_mm", "scale", "plane_lean_deg") if k in facts}
    piece.facts = said | {"pieces": len(found), "piece_mm3": size}
    return points, faces


def _alike(kind, facts):
    if facts["residual_mm"] > UNLIKE_MM[kind]:
        raise Refused(
            f"the two do not lie on each other: {facts['residual_mm']:.1f} mm apart, "
            f"{UNLIKE_MM[kind]} are allowed"
        )


def _from_reference(piece, modes=12):
    """The reference shape laid over the structure: points, triangles, facts."""
    _needs_shape(piece)
    try:
        found = reference.fit(piece, piece.outline, piece.shape, modes=modes, whole=False)
    except (ValueError, np.linalg.LinAlgError) as error:
        raise Refused(str(error)) from None
    if found.misfit_mm > MISFIT_MM:
        raise Refused(f"the reference shape does not fit: {found.misfit_mm:.1f} mm from the outlines")
    facts = {"residual_mm": found.misfit_mm, "scale": found.scale}
    return found.points, piece.shape.triangles, facts


def _from_mirror(piece):
    if piece.paired:
        raise Refused("this is the left or the right one of a pair: it has no mid-plane of its own")
    points, triangles, facts = infer.mirrored(piece.measured_points, piece.measured_triangles)
    _alike("symmetry", facts)
    return points, triangles, facts


def _from_next(piece, which):
    other = (piece.neighbours or {}).get(which)
    if other is None:
        raise Refused(f"the model has no structure of this kind next to it, {which}")
    points, facts = infer.brought_over(*other, piece.measured_points)
    _alike("neighbour", facts)
    return points, other[1], facts


def infer_reference(piece, **given):
    donor = _from_reference(piece, given["modes"])
    return _inferred(piece, *donor[:2], given["which"], given["reach_mm"], donor[2])


def infer_symmetry(piece, **given):
    donor = _from_mirror(piece)
    return _inferred(piece, *donor[:2], given["which"], given["reach_mm"], donor[2])


def infer_neighbour(piece, **given):
    donor = _from_next(piece, given["neighbour"])
    return _inferred(piece, *donor[:2], given["which"], given["reach_mm"], donor[2])


def _uncut(piece, points, triangles, donors, taken_from):
    """The missing piece that a part belongs to, as it is without a limit on its reach.

    That of the basis which the part was taken from; for a drawn part that of whichever basis has most
    of it. The part itself, if no piece holds at least half of it.
    """
    names = [taken_from] if taken_from else [n for n in donors if n != "symmetry"]
    cells = infer.cells_of(piece, points, triangles)
    best = 0.5, (points, triangles)
    for name in names:
        if name not in donors or name == "symmetry":
            continue
        kind = "infer_reference" if name == "reference_shape" else "infer_neighbour"
        reach = CATALOGUE[kind]["parameters"]["reach_mm"]["high"]
        for _, p, t in infer.missing(piece, *donors[name][:2], reach_mm=reach):
            share = infer.share_in(cells, p, t)
            if share > best[0]:
                best = share, (p, t)
    return best[1]


def support(piece, points, triangles, taken_from=None):
    """How much of a part every basis that can be asked would put there too, in per cent.

    ``{"reference_shape": 80.0, "symmetry": …, "above": …, "below": …}``. A basis that does not lie on
    the structure is left out. So is the mirror image for a part that lies on the mid-plane itself:
    what is missing there is missing in the mirror as well. That question is put to the whole missing
    piece and not to the part, which a small ``reach_mm`` may have cut: otherwise a short piece of a
    process would be asked for more agreement than the long one that holds it. ``taken_from``: the
    basis that the part came from.
    """
    ways = {
        "reference_shape": lambda: _from_reference(piece),
        "symmetry": lambda: _from_mirror(piece),
        "above": lambda: _from_next(piece, "above"),
        "below": lambda: _from_next(piece, "below"),
    }
    cells = infer.cells_of(piece, points, triangles)
    out, donors = {}, {}
    for name, way in ways.items():
        try:
            donors[name] = way()
        except Refused:
            continue
    if "symmetry" in donors:
        whole = _uncut(piece, points, triangles, donors, taken_from)
        if infer.on_mid_plane(infer.cells_of(piece, *whole), *whole, donors["symmetry"][2]["plane"]):
            del donors["symmetry"]
    for name, (donor, faces, _) in donors.items():
        out[name] = 100 * infer.share_in(cells, donor, faces)
    return out


NUMPY_OPERATIONS = {
    "reset": reset,
    "rebuild": rebuild,
    "fit_reference": fit_reference,
    "sharpen": sharpen,
    "complete": complete,
    "smooth": smooth,
    "fair": fair,
    "restore_volume": restore_volume,
    "pull_back": pull_back,
    "close_notches": close_notches,
    "drop_specks": drop_specks,
    "tube": tube,
    "bridge": bridge,
    "ghost": ghost,
    "infer_reference": infer_reference,
    "infer_symmetry": infer_symmetry,
    "infer_neighbour": infer_neighbour,
}
