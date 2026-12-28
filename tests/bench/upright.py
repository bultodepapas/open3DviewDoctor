"""Upright round phantoms on thick slices: an image that depends on the distance from an axis only,
and tubes whose cut is a circle of a known radius. Lengths in mm, the axis at x = y = 0."""

import numpy as np

from trasluz.bench import Case, View
from trasluz.core.volume import Volume
from trasluz.fuse.register import Registration
from trasluz.mesh import TriangleMesh

PIXEL, INTERVAL, ACROSS, SLICES = 0.5, 4.0, 140, 24


def picture(value, off=None) -> Volume:
    """``value``: grey value at (distance from the axis, height). ``off``: per slice, how far (x, y)
    the slice was taken beside its place. Each pixel is the mean over its area."""
    affine = np.diag([PIXEL, PIXEL, INTERVAL, 1.0])
    affine[:3, 3] = -(np.array([ACROSS, ACROSS, SLICES]) - 1) / 2 * [PIXEL, PIXEL, INTERVAL]
    side = (np.arange(ACROSS) - (ACROSS - 1) / 2) * PIXEL
    x, y = np.meshgrid(side, side, indexing="ij")
    out = np.zeros((ACROSS, ACROSS, SLICES), np.float32)
    for k in range(SLICES):
        dx, dy = (0, 0) if off is None else off[k]
        z = (k - (SLICES - 1) / 2) * INTERVAL
        for a in (-PIXEL / 3, 0, PIXEL / 3):
            for b in (-PIXEL / 3, 0, PIXEL / 3):
                out[..., k] += value(np.hypot(x - dx + a, y - dy + b), z) / 9
    return Volume(out, affine)


def tube(radius, half=41.0, angles=None, centre=(0.0, 0.0), rings=45) -> TriangleMesh:
    """``radius``: a number, or a function of (angle, height)."""
    angle = np.arange(96) * 2 * np.pi / 96 if angles is None else angles
    n, heights = len(angle), np.linspace(-half, half, rings)
    shape = radius if callable(radius) else (lambda a, z: np.full(n, float(radius)))
    walls = [np.column_stack([shape(angle, z) * np.cos(angle), shape(angle, z) * np.sin(angle), np.full(n, z)]) for z in heights]
    points = np.concatenate([*walls, [[0, 0, -half], [0, 0, half]]]) + [*centre, 0]
    j, k, top = np.arange(n), (np.arange(n) + 1) % n, (rings - 1) * n
    triangles = []
    for i in range(rings - 1):
        a, b, c, d = i * n + j, i * n + k, (i + 1) * n + j, (i + 1) * n + k
        triangles += [np.column_stack([a, b, d]), np.column_stack([a, d, c])]
    triangles += [np.column_stack([np.full(n, rings * n), k, j]), np.column_stack([np.full(n, rings * n + 1), top + j, top + k])]
    return TriangleMesh(points, np.concatenate(triangles))


def two_series(image: Volume, disagreement_mm=0.0, thickness_mm=None) -> Case:
    """A home series that says nothing, and a judge ``v2`` whose registration is known."""
    nothing = image.with_data(np.zeros(image.shape, np.uint8))
    case = Case((View("v1", image, nothing), View("v2", image, nothing, thickness_mm=thickness_mm)), {1: "tube"})
    case._moved["v2"] = Registration(np.eye(4), True, "ok", disagreement_mm, 0.0, 0.0)
    return case
