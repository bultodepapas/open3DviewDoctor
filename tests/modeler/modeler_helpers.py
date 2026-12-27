"""A phantom with everything the modeller's checks care about, and ways to spoil a surface."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from trasluz.mesh import TriangleMesh
from trasluz.phantoms.generate import Item, render
from trasluz.phantoms.grids import make_grid
from trasluz.phantoms.shapes import Box, BoxUnion, Cylinder, Sphere

SPACING = (1.0, 1.0, 4.0)


@dataclass(frozen=True)
class Apart:
    """Solids that lie apart, as one structure in several pieces."""

    parts: tuple

    @property
    def volume_mm3(self):
        return sum(p.volume_mm3 for p in self.parts)

    @property
    def centroid_lps(self):
        return sum(p.volume_mm3 * p.centroid_lps for p in self.parts) / self.volume_mm3

    def signed_distance(self, points):
        return np.min([p.signed_distance(points) for p in self.parts], axis=0)

    def describe(self):
        return {"shape": "apart", "parts": [p.describe() for p in self.parts]}


def scene():
    """Slices 4 mm apart. A chiral block, a pair of unequal balls, a rod in two pieces with a gap
    of 6 mm, and a tube that leaves the scan at both ends."""
    block = BoxUnion((Box((0, -20, 0), (24, 16, 32)), Box((-7, -20, 20), (10, 8, 8))))
    rod = Apart((
        Cylinder((0, 14, -16), (0, 0, 1), 4, 26),
        Cylinder((0, 14, 16), (0, 0, 1), 4, 26),
    ))  # fmt: skip
    items = [
        Item("block", block, 100.0),
        Item("ball_left", Sphere((28, 0, 0), 11), 200.0, side="left"),
        Item("ball_right", Sphere((-28, 0, 4), 9), 200.0, side="right"),
        Item("rod", rod, 300.0),
        Item("tube", Cylinder((22, 22, 0), (0, 0, 1), 5, 200), 400.0),
    ]
    return render("modeller_scene", items, (90, 70, 21), make_grid((90, 70, 21), SPACING))


def normals(mesh):
    n = np.zeros_like(mesh.points)
    for c in range(3):
        np.add.at(n, mesh.triangles[:, c], mesh.area_vectors())
    return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)


def grown(mesh, by):
    return TriangleMesh(mesh.points + by * normals(mesh), mesh.triangles)


def moved(mesh, by):
    return TriangleMesh(mesh.points + np.asarray(by, dtype=float), mesh.triangles)


def mirrored(mesh, centre_x):
    return TriangleMesh(
        mesh.points * [-1, 1, 1] + [2 * centre_x, 0, 0], mesh.triangles[:, ::-1]
    )


def with_ball(mesh, centre, radius, n=16):
    """The surface and, apart from it, a closed ball."""
    u, v = np.meshgrid(np.arange(1, n) * np.pi / n, np.arange(2 * n) * np.pi / n, indexing="ij")
    ring = np.stack([np.sin(u) * np.cos(v), np.sin(u) * np.sin(v), np.cos(u)], axis=-1)
    points = np.concatenate([ring.reshape(-1, 3), [[0, 0, 1], [0, 0, -1]]]) * radius + centre
    m, t = 2 * n, []
    j = np.arange(m)
    k = (j + 1) % m
    for i in range(n - 2):
        a, b = i * m + j, i * m + k
        t += [np.column_stack([a, a + m, b + m]), np.column_stack([a, b + m, b])]
    top, last = len(points) - 2, (n - 2) * m
    t += [np.column_stack([np.full(m, top), j, k])]
    t += [np.column_stack([np.full(m, top + 1), last + k, last + j])]
    return TriangleMesh(
        np.concatenate([mesh.points, points]),
        np.concatenate([mesh.triangles, *(x + len(mesh.points) for x in t)]),
    )


def bumped(mesh, at, height, width):
    """Points near ``at`` pushed out (or, with a negative height, in)."""
    near = mesh.points[np.linalg.norm(mesh.points - at, axis=1).argmin()]
    weight = np.exp(-((mesh.points - near) ** 2).sum(axis=1) / (2 * width**2))
    return TriangleMesh(mesh.points + height * weight[:, None] * normals(mesh), mesh.triangles)


def without_piece(mesh, keep):
    """Only the triangles whose corners all satisfy ``keep``."""
    ok = keep(mesh.points)
    triangles = mesh.triangles[ok[mesh.triangles].all(axis=1)]
    used, back = np.unique(triangles, return_inverse=True)
    return TriangleMesh(mesh.points[used], back.reshape(-1, 3))
