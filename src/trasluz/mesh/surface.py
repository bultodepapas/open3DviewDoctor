"""A triangle mesh in LPS millimetres and the facts we state about it."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from pydantic import BaseModel, ConfigDict


@dataclass(frozen=True)
class TriangleMesh:
    """``points`` (n, 3) float64 in patient LPS mm; ``triangles`` (m, 3) point indices.

    Seen from outside the structure, the corners of a triangle run counter-clockwise.
    """

    points: np.ndarray
    triangles: np.ndarray

    def __post_init__(self) -> None:
        points = np.asarray(self.points, dtype=np.float64)
        triangles = np.asarray(self.triangles, dtype=np.int64)
        if points.ndim != 2 or points.shape[1] != 3:
            raise ValueError(f"points must have shape (n, 3); got {points.shape}")
        if triangles.ndim != 2 or triangles.shape[1] != 3:
            raise ValueError(f"triangles must have shape (m, 3); got {triangles.shape}")
        if not np.all(np.isfinite(points)):
            raise ValueError("a point is not finite")
        if len(triangles) and (triangles.min() < 0 or triangles.max() >= len(points)):
            raise ValueError("a triangle refers to a point that does not exist")
        object.__setattr__(self, "points", points)
        object.__setattr__(self, "triangles", triangles)

    def area_vectors(self) -> np.ndarray:
        """Per triangle: outward normal times area (mm^2)."""
        a, b, c = (self.points[self.triangles[:, n]] for n in range(3))
        return 0.5 * np.cross(b - a, c - a)

    def point_normals(self) -> np.ndarray:
        """Unit normals per point, weighted by triangle area."""
        area = self.area_vectors()
        total = np.stack(
            [
                np.bincount(self.triangles.ravel(), np.repeat(area[:, c], 3), len(self.points))
                for c in range(3)
            ],
            axis=1,
        )
        length = np.linalg.norm(total, axis=1, keepdims=True)
        # A point whose triangles cancel out has no direction; glTF still needs a unit vector.
        fallback = np.array([0.0, 0.0, 1.0])
        return np.where(length > 1e-12, total / np.maximum(length, 1e-12), fallback)


class MeshStats(BaseModel):
    model_config = ConfigDict(extra="forbid")

    n_points: int
    n_triangles: int
    watertight: bool
    open_edges: int
    crowded_edges: int
    signed_volume_mm3: float


def signed_volume_mm3(mesh: TriangleMesh) -> float:
    """Enclosed volume by the divergence theorem. Negative when the triangles face inwards."""
    if not len(mesh.triangles):
        return 0.0
    # Shifting to the mesh avoids cancellation far from the origin.
    p = mesh.points - mesh.points.mean(axis=0)
    a, b, c = (p[mesh.triangles[:, n]] for n in range(3))
    return float(np.einsum("ij,ij->", a, np.cross(b, c)) / 6.0)


def mesh_stats(mesh: TriangleMesh) -> MeshStats:
    """Counts, volume and watertightness.

    Watertight means: at least one triangle, every edge shared by exactly two
    triangles, and those two run along it in opposite directions.
    """
    t = mesh.triangles
    start, end = t.ravel(), np.roll(t, -1, axis=1).ravel()
    lo, hi = np.minimum(start, end), np.maximum(start, end)
    _, inverse, counts = np.unique(
        lo * max(len(mesh.points), 1) + hi, return_inverse=True, return_counts=True
    )
    balance = np.bincount(inverse, np.where(start < end, 1, -1), len(counts))
    return MeshStats(
        n_points=len(mesh.points),
        n_triangles=len(t),
        watertight=bool(len(t) and np.all(counts == 2) and np.all(balance == 0)),
        open_edges=int(np.sum(counts == 1)),
        crowded_edges=int(np.sum(counts > 2)),
        signed_volume_mm3=signed_volume_mm3(mesh),
    )
