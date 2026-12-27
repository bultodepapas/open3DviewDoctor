"""Distance between surfaces: the only implementation in the project.

``trasluz.verify.roundtrip`` documents how gate 5 uses it.
"""

from __future__ import annotations

import numpy as np
from vtkmodules.util.numpy_support import numpy_to_vtk, vtk_to_numpy
from vtkmodules.vtkCommonCore import vtkDoubleArray
from vtkmodules.vtkFiltersCore import vtkImplicitPolyDataDistance

from .polydata import to_polydata
from .surface import TriangleMesh
from .threads import use_vtk_threads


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
    use_vtk_threads()
    distance = vtkImplicitPolyDataDistance()
    distance.SetInput(to_polydata(mesh))
    out = vtkDoubleArray()
    distance.FunctionValue(numpy_to_vtk(np.ascontiguousarray(points), deep=True), out)
    return np.abs(vtk_to_numpy(out))


def weighted_percentile(values: np.ndarray, weights: np.ndarray, q: float) -> float:
    """Smallest value such that at least ``q`` percent of the weight is at or below it."""
    order = np.argsort(values)
    total = np.cumsum(weights[order])
    at = np.searchsorted(total, q / 100 * total[-1])
    return float(values[order][min(at, len(values) - 1)])
