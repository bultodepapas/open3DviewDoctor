"""Distance between surfaces: the only implementation in the project.

``trasluz.verify.roundtrip`` documents how gate 5 uses it, docs/runs.md how two runs are compared.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from vtkmodules.util.numpy_support import numpy_to_vtk, vtk_to_numpy
from vtkmodules.vtkCommonCore import reference, vtkDoubleArray
from vtkmodules.vtkCommonDataModel import vtkStaticCellLocator
from vtkmodules.vtkFiltersCore import vtkImplicitPolyDataDistance

from .polydata import to_polydata
from .surface import TriangleMesh
from .threads import use_vtk_threads

#: How many of the samples and triangles that may be farthest away are measured first.
_FIRST = 100
#: A triangle that moved farther than this, as a share of the full mesh's longest side, counts
#: as gone. Above this share of gone triangles every point of the full mesh is measured.
_SHIFT, _MANY = 0.05, 0.25
#: Added to a limit, in mm, so that rounding cannot make it too low.
_ROUNDING = 1e-6


def surface_samples(mesh: TriangleMesh, max_side: float) -> tuple[np.ndarray, np.ndarray]:
    """Sample points and the area (mm^2) each one stands for.

    Samples sit at every triangle corner and at the centre of every triangle; a
    triangle with a side longer than ``max_side`` is first divided evenly. A quarter
    of a triangle's area goes to its centre and a quarter to each corner.
    """
    corners = mesh.points[mesh.triangles]
    sides = np.linalg.norm(corners - np.roll(corners, -1, axis=1), axis=2).max(axis=1)
    parts = np.maximum(np.ceil(sides / max_side), 1).astype(np.int64)
    area = np.linalg.norm(mesh.area_vectors(), axis=1)
    whole = parts == 1
    corner_area = np.bincount(
        mesh.triangles[whole].ravel(), np.repeat(area[whole] / 4, 3), len(mesh.points)
    )
    points, weights = [mesh.points, corners[whole].mean(axis=1)], [corner_area, area[whole] / 4]
    for n in np.unique(parts[~whole]):
        sel = parts == n
        for bary, share in _subdivision(int(n)):
            points.append(np.einsum("c,tcx->tx", bary, corners[sel]))
            weights.append(area[sel] * share)
    return np.concatenate(points), np.concatenate(weights)


def _subdivision(n: int):
    """Barycentric positions and area shares for a triangle divided into n^2 equal parts."""
    shares: dict[tuple[int, int], float] = {}
    for a in range(n):
        for b in range(n - a):
            cells = [[(a, b), (a + 1, b), (a, b + 1)]]
            if a + b < n - 1:
                cells.append([(a + 1, b), (a + 1, b + 1), (a, b + 1)])
            for cell in cells:
                centre = (sum(c[0] for c in cell), sum(c[1] for c in cell))
                for spot in [(3 * u, 3 * v) for u, v in cell] + [centre]:
                    shares[spot] = shares.get(spot, 0.0) + 1 / (4 * n * n)
    for (a, b), share in shares.items():
        u, v = a / (3 * n), b / (3 * n)
        yield np.array([1 - u - v, u, v]), share


def distance_to_surface(points: np.ndarray, mesh: TriangleMesh) -> np.ndarray:
    """Exact distance from each point to the nearest point of ``mesh``, never negative."""
    return np.abs(signed_distance_to_surface(points, mesh))


def signed_distance_to_surface(points: np.ndarray, mesh: TriangleMesh) -> np.ndarray:
    """The same, negative inside. The sign means something only where ``mesh`` is closed and its
    triangles face outwards."""
    use_vtk_threads()
    distance = vtkImplicitPolyDataDistance()
    distance.SetInput(to_polydata(mesh))
    out = vtkDoubleArray()
    distance.FunctionValue(numpy_to_vtk(np.ascontiguousarray(points), deep=True), out)
    return vtk_to_numpy(out).copy()


def facing(points: np.ndarray, mesh: TriangleMesh) -> np.ndarray:
    """The unit normal of the triangle nearest to each point."""
    locator = vtkStaticCellLocator()
    locator.SetDataSet(to_polydata(mesh))
    locator.BuildLocator()
    spot, cell, sub, square = [0.0, 0.0, 0.0], reference(0), reference(0), reference(0.0)
    nearest = np.empty(len(points), dtype=np.int64)
    for n, p in enumerate(points):
        locator.FindClosestPoint(p, spot, cell, sub, square)
        nearest[n] = cell.get()
    normals = mesh.area_vectors()[nearest]
    return normals / np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-12)


@dataclass(frozen=True)
class Farthest:
    """The place on one surface that is farthest from another one."""

    mm: float
    at: tuple[float, float, float]
    """Patient LPS millimetres, on the first surface."""


def farthest(source: TriangleMesh, other: TriangleMesh, max_side: float = 1.0) -> Farthest:
    """Over every corner of ``source`` and places at most ``max_side`` apart on its triangles.

    Between two such places the distance can be larger by at most half of ``max_side``.
    """
    points, _ = surface_samples(source, max_side)
    mm = distance_to_surface(points, other)
    most = int(np.argmax(mm))
    return Farthest(float(mm[most]), tuple(float(x) for x in points[most]))


@dataclass(frozen=True)
class Distances:
    """From one surface to another. Mean and 95th percentile are weighted by area."""

    mean: float
    p95: float
    max: float

    @classmethod
    def of(cls, values: np.ndarray, area: np.ndarray) -> Distances:
        return cls(
            float(np.average(values, weights=area)),
            weighted_percentile(values, area, 95),
            float(values.max()),
        )


def one_way(source: TriangleMesh, other: TriangleMesh, max_side: float) -> Distances:
    """How far ``source`` is from ``other``, in mm. The other way round can give other values."""
    points, area = surface_samples(source, max_side)
    return Distances.of(distance_to_surface(points, other), area)


@dataclass(frozen=True)
class Gap:
    """How far two surfaces are apart."""

    mm: float
    """The largest distance found, over samples of both surfaces."""
    places: np.ndarray
    """The samples, on either surface, that are farther than the bound from the other one."""


@dataclass(frozen=True)
class _Version:
    """One measured version of the simplified mesh, its triangles ordered by name."""

    names: np.ndarray
    corners: np.ndarray
    parts: np.ndarray
    limit: np.ndarray
    """Per triangle: no sample of it is farther from the full mesh than this."""
    back: np.ndarray
    """Per point of the full mesh: it is no farther from this version than this."""


class LargestDistance:
    """Largest distance between one full mesh and one simplified version of it after another.

    The result is the largest value of ``distance_to_surface`` over ``surface_samples`` of
    the simplified mesh and over the points of the full one. The longest side of the full
    mesh sets how densely the simplified one is sampled.

    From one version to the next most triangles only shift a little, and that limits how
    much a distance can change. So the last result gives an upper limit for the new one,
    and only samples that could hold the largest distance, or one above the bound, are
    measured again. No sample that could change the result is left out:

    - a sample of a triangle that shifted by at most s is at most s farther away;
    - so is a point of the full mesh, if the triangle nearest to it is still there. If
      that triangle is gone, the point lies near a triangle that is gone, and all such
      points are measured.
    """

    def __init__(self, full: TriangleMesh) -> None:
        self._full = full
        corners = full.points[full.triangles]
        self._side = float(np.linalg.norm(corners - np.roll(corners, -1, axis=1), axis=2).max())
        self._last: _Version | None = None

    def measure(self, mesh: TriangleMesh, names: np.ndarray, bound: float) -> Gap:
        """``names``: an integer per triangle that finds the same triangle in the last version.

        A wrong match costs time and never changes the result: every limit comes from
        where the corners are.
        """
        order = np.argsort(names, kind="stable")
        triangles = mesh.triangles.take(order, axis=0)
        corners = mesh.points.take(triangles, axis=0)
        sides = np.linalg.norm(corners - np.roll(corners, -1, axis=1), axis=2).max(axis=1)
        parts = np.maximum(np.ceil(sides / self._side), 1).astype(np.int64)
        limit, back = self._limits(corners, names[order], parts)
        largest, far = 0.0, []
        first = _to_start_with(back), _to_start_with(limit)
        for chosen in (first, None):
            if chosen is None:  # what could still be larger, or above the bound
                enough = min(largest, bound)
                chosen = (back > enough) & ~first[0], (limit > enough) & ~first[1]
            points, rows = (np.flatnonzero(c) for c in chosen)
            if len(points):
                samples = self._full.points.take(points, axis=0)
                back[points] = mm = distance_to_surface(samples, mesh)
                far.append(samples[mm > bound])
                largest = max(largest, float(mm.max()))
            if len(rows):
                samples, owner, used = _samples_of(mesh.points, triangles, corners, parts, rows)
                mm = distance_to_surface(samples, self._full)
                at_corner = np.zeros(len(mesh.points))
                at_corner[used] = mm[: len(used)]
                limit[rows] = at_corner[triangles[rows]].max(axis=1)
                np.maximum.at(limit, owner, mm[len(used) :])
                far.append(samples[mm > bound])
                largest = max(largest, float(mm.max()))
        self._last = _Version(names[order], corners, parts, limit, back)
        return Gap(largest, np.concatenate(far))

    def _limits(self, corners, names, parts) -> tuple[np.ndarray, np.ndarray]:
        """Upper limits for the new version, as in ``_Version``. Infinite where unknown."""
        limit, back = np.full(len(names), np.inf), np.full(len(self._full.points), np.inf)
        last = self._last
        if last is None:
            return limit, back
        at = np.minimum(np.searchsorted(last.names, names), len(last.names) - 1)
        known = np.flatnonzero((last.names[at] == names) & (last.parts[at] == parts))
        at = at[known]
        moved = np.linalg.norm(corners[known] - last.corners[at], axis=2).max(axis=1)
        limit[known] = last.limit[at] + moved + _ROUNDING
        still = moved <= _SHIFT * self._side
        gone = np.ones(len(last.names), dtype=bool)
        gone[at[still]] = False
        if np.count_nonzero(gone) < _MANY * len(gone):
            shift = float(moved[still].max(initial=0.0))
            back = last.back + shift + _ROUNDING
            back[self._near(last.corners[gone], last.parts[gone], float(last.back.max()))] = np.inf
        return limit, back

    def _near(self, corners: np.ndarray, parts: np.ndarray, reach: float) -> np.ndarray:
        """Points of the full mesh that may be within ``reach`` of some triangles. Boolean.

        Every spot of a triangle is within the full mesh's longest side of a sample, so
        those points are in the grid cell of a sample or in a cell next to it.
        """
        points = self._full.points
        if not len(corners):
            return np.zeros(len(points), dtype=bool)
        size = reach + self._side
        every = np.arange(3 * len(corners)).reshape(-1, 3)
        samples, _, _ = _samples_of(
            corners.reshape(-1, 3), every, corners, parts, np.arange(len(corners))
        )
        low = np.minimum(points.min(axis=0), samples.min(axis=0)) - size
        cell = np.floor((samples - low) / size).astype(np.int64)
        marked = np.zeros(
            np.maximum(cell.max(axis=0), np.floor((points.max(axis=0) - low) / size)).astype(int)
            + 2,
            dtype=bool,
        )
        for step in np.ndindex(3, 3, 3):
            marked[tuple((cell + step - 1).T)] = True
        return marked[tuple(np.floor((points - low) / size).astype(np.int64).T)]


def _to_start_with(limit: np.ndarray) -> np.ndarray:
    """What to measure first: all that is unknown, and what is probably farthest away."""
    if len(limit) <= _FIRST:
        return np.ones(len(limit), dtype=bool)
    first = np.isinf(limit)
    first[np.argpartition(limit, -_FIRST)[-_FIRST:]] = True
    return first


def _samples_of(points, triangles, corners, parts, rows):
    """The ``surface_samples`` of some triangles, each corner once.

    Returns the samples, corners first; the triangle that each of the others lies on; and
    the numbers of the corners.
    """
    on = np.zeros(len(points), dtype=bool)
    on[triangles.take(rows, axis=0)] = True
    used = np.flatnonzero(on)
    samples, owner = [points.take(used, axis=0)], []
    for n in np.unique(parts[rows]):
        sel = rows[parts[rows] == n]
        some = corners.take(sel, axis=0)
        for bary, _ in _subdivision(int(n)):
            if bary.max() < 1:
                samples.append(np.einsum("c,tcx->tx", bary, some))
                owner.append(sel)
    return np.concatenate(samples), np.concatenate(owner), used


def weighted_percentile(values: np.ndarray, weights: np.ndarray, q: float) -> float:
    """Smallest value such that at least ``q`` percent of the weight is at or below it."""
    order = np.argsort(values)
    total = np.cumsum(weights[order])
    at = np.searchsorted(total, q / 100 * total[-1])
    return float(values[order][min(at, len(values) - 1)])
