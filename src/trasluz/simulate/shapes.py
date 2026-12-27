"""Closed meshes whose sections and shadows are known, for the tests and the experiments."""

from __future__ import annotations

import numpy as np

from trasluz.mesh import TriangleMesh

_FACES = np.array([[0, 1, 3], [0, 3, 2], [4, 7, 5], [4, 6, 7], [0, 5, 1], [0, 4, 5],
                   [2, 3, 7], [2, 7, 6], [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]])  # fmt: skip


def box(centre, size) -> TriangleMesh:
    corners = np.array([[i, j, k] for i in (-1, 1) for j in (-1, 1) for k in (-1, 1)]) / 2
    return TriangleMesh(corners * size + np.asarray(centre, dtype=float), _FACES)


def ball(centre, radius: float, n: int = 48) -> TriangleMesh:
    u, v = np.meshgrid(np.arange(1, n) * np.pi / n, np.arange(2 * n) * np.pi / n, indexing="ij")
    ring = np.stack([np.sin(u) * np.cos(v), np.sin(u) * np.sin(v), np.cos(u)], axis=-1)
    points = np.concatenate([ring.reshape(-1, 3), [[0, 0, 1], [0, 0, -1]]])
    m, j = 2 * n, np.arange(2 * n)
    k, t = (j + 1) % m, []
    for i in range(n - 2):
        a, b = i * m + j, i * m + k
        t += [np.column_stack([a, a + m, b + m]), np.column_stack([a, b + m, b])]
    top, last = len(points) - 2, (n - 2) * m
    t += [np.column_stack([np.full(m, top), j, k])]
    t += [np.column_stack([np.full(m, top + 1), last + k, last + j])]
    return TriangleMesh(points * radius + np.asarray(centre, dtype=float), np.concatenate(t))


def chiral(centre) -> TriangleMesh:
    """An upright bar with an arm to the patient's left at the top and one to the back at the foot.
    No turn takes it to its mirror image."""
    c = np.asarray(centre, dtype=float)
    bar = box(c + [0, 0, 0], (10, 10, 40))
    left = box(c + [15, 0, 12], (20, 8, 8))
    back = box(c + [0, 12, -14], (6, 14, 8))
    points = np.concatenate([bar.points, left.points, back.points])
    return TriangleMesh(
        points, np.concatenate([bar.triangles, left.triangles + 8, back.triangles + 16])
    )


def joined(*meshes: TriangleMesh) -> TriangleMesh:
    start = np.cumsum([0, *(len(m.points) for m in meshes)])
    return TriangleMesh(
        np.concatenate([m.points for m in meshes]),
        np.concatenate([m.triangles + s for m, s in zip(meshes, start, strict=False)]),
    )
