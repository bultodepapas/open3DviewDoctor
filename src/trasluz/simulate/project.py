"""Projections: what an X-ray machine would record of the model, or of a CT.

A ``View`` is a point source and a flat detector, placed in the patient's LPS millimetres. The rows
and columns of the picture are fixed by the detector's own axes, so left and right in the picture
follow from the geometry and from nothing else. ``sides`` says which side of the body lies towards
each edge of the picture.

    thickness    how many millimetres of the model each ray passes through: exact for a closed mesh
    attenuation  the sum of a CT's density along each ray: a radiograph of the scan itself
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np
from scipy import ndimage

from trasluz.core.volume import Volume
from trasluz.mesh import TriangleMesh

#: Attenuation of water at the usual energies, per mm. Only the scale of a picture depends on it.
WATER_PER_MM = 0.02

LETTERS = ((np.array([1.0, 0, 0]), "L", "R"), (np.array([0, 1.0, 0]), "P", "A"),
           (np.array([0, 0, 1.0]), "S", "I"))  # fmt: skip


@dataclass(frozen=True)
class View:
    source: np.ndarray
    corner: np.ndarray
    """LPS mm of the centre of pixel (0, 0)."""
    per_column: np.ndarray
    """LPS mm from one column to the next."""
    per_row: np.ndarray
    shape: tuple[int, int]

    @property
    def matrix(self) -> np.ndarray:
        """Takes a position relative to the source to (column, row, 1) times its share of the way."""
        return np.linalg.inv(
            np.column_stack([self.per_column, self.per_row, self.corner - self.source])
        )

    @property
    def pixel_mm(self) -> float:
        return float(np.linalg.norm(self.per_column))

    def project(self, points: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """((row, column), share of the way from the source to the detector's plane)."""
        q = (np.asarray(points, dtype=float) - self.source) @ self.matrix.T
        return q[..., [1, 0]] / q[..., 2:], q[..., 2]

    def rays(self) -> np.ndarray:
        """From the source to every pixel, shape (rows, columns, 3)."""
        r, c = np.meshgrid(*map(np.arange, self.shape), indexing="ij")
        return (
            self.corner - self.source + c[..., None] * self.per_column + r[..., None] * self.per_row
        )

    def moved(self, rotation: np.ndarray, about: np.ndarray, shift: np.ndarray) -> View:
        """The view as seen by a body that is turned about a point and then shifted.

        The body stays where it is; source and detector make the opposite movement.
        """
        back = rotation.T

        def of(p):
            return (p - shift - about) @ back.T + about

        return replace(
            self, source=of(self.source), corner=of(self.corner),
            per_column=back @ self.per_column, per_row=back @ self.per_row,
        )  # fmt: skip

    def coarser(self, factor: int) -> View:
        """The same picture with pixels ``factor`` times as large, each the middle of its block."""
        n = factor
        return replace(
            self,
            corner=self.corner + (n - 1) / 2 * (self.per_column + self.per_row),
            per_column=self.per_column * n,
            per_row=self.per_row * n,
            shape=(self.shape[0] // n, self.shape[1] // n),
        )

    def part(self, rows: slice, columns: slice) -> View:
        return replace(
            self,
            corner=self.corner + columns.start * self.per_column + rows.start * self.per_row,
            shape=(rows.stop - rows.start, columns.stop - columns.start),
        )

    def sides(self) -> dict[str, str]:
        """Which side of the body lies towards each edge of the picture."""

        def letter(v: np.ndarray) -> str:
            size = [abs(float(v @ a)) for a, _, _ in LETTERS]
            axis, plus, minus = LETTERS[int(np.argmax(size))]
            return plus if v @ axis > 0 else minus

        return {
            "right": letter(self.per_column), "left": letter(-self.per_column),
            "bottom": letter(self.per_row), "top": letter(-self.per_row),
        }  # fmt: skip


#: Direction of the rays, and of the picture's columns, in LPS. Rows run from head to foot.
#: From the front and from the back the patient's right side is on the left of the picture, as
#: radiographs are read.
STANDARD = {
    "front": ((0, 1, 0), (1, 0, 0)),
    "back": ((0, -1, 0), (1, 0, 0)),
    "left_side": ((-1, 0, 0), (0, 1, 0)),
    "right_side": ((1, 0, 0), (0, 1, 0)),
}


def standard_view(
    name: str,
    centre: np.ndarray,
    size_mm: tuple[float, float],
    pixel_mm: float,
    *,
    source_to_detector_mm: float = 1150.0,
    centre_to_detector_mm: float = 150.0,
    parallel: bool = False,
) -> View:
    """A usual set-up. ``name`` says where the rays come from: the source stands on that side.

    ``size_mm``: height and width of the detector. ``parallel``: rays without divergence.
    """
    ray, column = (np.array(v, dtype=float) for v in STANDARD[name])
    row = np.array([0, 0, -1.0])
    if parallel:
        source_to_detector_mm = 1e7
    shape = tuple(max(round(s / pixel_mm), 1) for s in size_mm)
    middle = np.asarray(centre, dtype=float) + ray * centre_to_detector_mm
    corner = middle - pixel_mm * ((shape[1] - 1) / 2 * column + (shape[0] - 1) / 2 * row)
    return View(
        middle - ray * source_to_detector_mm, corner, column * pixel_mm, row * pixel_mm, shape
    )


def _covered(spots: np.ndarray, triangles: np.ndarray, shape, chunk: int = 2_000_000):
    """Which pixel centres each projected triangle covers: (triangle, row, column, weights, sign)."""
    p = spots - np.array([1.234e-6, 2.718e-6])  # no pixel centre on an edge of a regular mesh
    corner = p[triangles]
    lo = np.maximum(np.ceil(corner.min(axis=1)), 0).astype(np.int64)
    hi = np.minimum(np.floor(corner.max(axis=1)), np.array(shape) - 1).astype(np.int64)
    size = np.maximum(hi - lo + 1, 0)
    count = size[:, 0] * size[:, 1]
    hit = np.flatnonzero(count)
    batches = np.cumsum(count[hit]) // chunk
    for b in np.unique(batches):
        some = hit[batches == b]
        tri = np.repeat(some, count[some])
        n = np.arange(len(tri)) - np.repeat(np.cumsum(count[some]) - count[some], count[some])
        i, j = lo[tri, 0] + n // size[tri, 1], lo[tri, 1] + n % size[tri, 1]
        at = np.stack([i, j], axis=1).astype(float)
        weights = []
        for m in range(3):
            a, c = triangles[tri, (m + 1) % 3], triangles[tri, (m + 2) % 3]
            # The same order from both sides of an edge, so that rounding cannot open a gap.
            swap = a > c
            first, second = np.where(swap, c, a), np.where(swap, a, c)
            d, e = p[second] - p[first], at - p[first]
            cross = d[:, 0] * e[:, 1] - d[:, 1] * e[:, 0]
            cross = np.where(cross == 0.0, np.finfo(float).tiny, cross)
            weights.append(np.where(swap, -cross, cross))
        w = np.stack(weights, axis=1)
        up, down = np.all(w > 0, axis=1), np.all(w < 0, axis=1)
        keep = up | down
        w = w[keep] / w[keep].sum(axis=1, keepdims=True)
        yield tri[keep], i[keep], j[keep], w, np.where(up[keep], 1.0, -1.0)


def thickness(mesh: TriangleMesh, view: View) -> np.ndarray:
    """Millimetres of the closed mesh along each ray."""
    spots, share = view.project(mesh.points)
    if (share <= 0).any():
        raise ValueError("a part of the model lies behind the source")
    total = np.zeros(view.shape[0] * view.shape[1])
    near = 1 / share
    for tri, i, j, w, sign in _covered(spots, mesh.triangles, view.shape):
        # On a flat triangle one over the share is linear in the picture.
        way = 1 / np.einsum("nc,nc->n", w, near[mesh.triangles[tri]])
        total += np.bincount(i * view.shape[1] + j, sign * way, len(total))
    # Which sign means "out" depends on the handedness of the detector's axes only.
    out = total.reshape(view.shape) * np.linalg.norm(view.rays(), axis=2)
    return np.maximum(-np.sign(np.linalg.det(view.matrix)) * out, 0.0)


def nearest(mesh: TriangleMesh, view: View) -> tuple[np.ndarray, np.ndarray]:
    """The first triangle each ray meets (-1: none) and its share of the way (inf: none)."""
    spots, share = view.project(mesh.points)
    near = 1 / share
    depth = np.full(view.shape[0] * view.shape[1], np.inf)
    which = np.full(len(depth), -1, dtype=np.int64)
    for tri, i, j, w, _ in _covered(spots, mesh.triangles, view.shape):
        way = 1 / np.einsum("nc,nc->n", w, near[mesh.triangles[tri]])
        at = i * view.shape[1] + j
        order = np.lexsort((way, at))
        first = order[np.r_[True, np.diff(at[order]) > 0]]
        closer = first[way[first] < depth[at[first]]]
        depth[at[closer]], which[at[closer]] = way[closer], tri[closer]
    return which.reshape(view.shape), depth.reshape(view.shape)


def attenuation(ct: Volume, view: View, *, step_mm: float | None = None) -> np.ndarray:
    """A radiograph of the CT itself: the line integral of its density, without a unit.

    ``ct`` holds Hounsfield units. Air counts as nothing. No scatter, no energy dependence.
    """
    density = np.maximum(ct.data.astype(np.float32) + 1000, 0) / 1000 * WATER_PER_MM
    return line_sum(Volume(density, ct.affine), view, step_mm=step_mm)


def line_sum(volume: Volume, view: View, *, step_mm: float | None = None) -> np.ndarray:
    """The integral of the values of a volume along each ray, per mm."""
    step = step_mm or min(volume.spacing) * 0.75
    rays = view.rays().reshape(-1, 3)
    length = np.linalg.norm(rays, axis=1)
    back = np.linalg.inv(volume.affine)
    start = back[:3, :3] @ view.source + back[:3, 3]
    way = rays @ back[:3, :3].T
    # Where each ray enters and leaves the box of the volume.
    with np.errstate(divide="ignore", invalid="ignore"):
        a = (-0.5 - start) / way
        b = (np.array(volume.shape) - 0.5 - start) / way
    low = np.nanmax(np.minimum(a, b), axis=1).clip(0, 1)
    high = np.nanmin(np.maximum(a, b), axis=1).clip(0, 1)
    out = np.zeros(len(rays))
    met = np.flatnonzero(high > low)
    if not len(met):
        return out.reshape(view.shape)
    count = np.ceil((high - low)[met] * length[met] / step).astype(int).clip(1)
    order = np.argsort(count)
    data = volume.data.astype(np.float32, copy=False)
    for some in np.array_split(order, max(int(count.sum() // 4_000_000), 1)):
        if not len(some):
            continue
        n = int(count[some].max())
        r = met[some]
        t = low[r, None] + (np.arange(n) + 0.5) / n * (high - low)[r, None]
        spot = start + t[..., None] * way[r, None]
        value = ndimage.map_coordinates(
            data, spot.reshape(-1, 3).T, order=1, mode="constant", cval=0.0
        ).reshape(len(r), n)
        out[r] = value.mean(axis=1) * (high - low)[r] * length[r]
    return out.reshape(view.shape)


def silhouette(depth: np.ndarray, least_mm: float = 0.5) -> np.ndarray:
    return depth > least_mm
