"""Paired synthetic acquisitions independent of the volume estimators.

For each object the native noisy stack is identical with and without an oblique
second view. Point samples define truth. Slabs integrate the continuous signal
directly along their own normals, including the noiseless plane to withhold.
"""

import numpy as np
from elastic import Slab
from scipy.spatial.transform import Rotation

from trasluz.core.volume import Volume

CASES = ("faint_parallel", "faint_oblique", "texture_parallel", "texture_oblique")
_NODES, _WEIGHTS = np.polynomial.legendre.leggauss(20)


def _signal(x, y, z, faint):
    # The positive contrast multiplier preserves the analytic 0.5 boundary.
    if faint:
        margin = 1.95 - np.hypot(np.hypot(x, y) - 4.9, z)
        contrast = 0.16
    else:
        radius = ((x / 6.1) ** 4 + (y / 4.2) ** 4 + (z / 7.3) ** 4) ** 0.25
        margin = 5.0 * (1.0 - radius)
        contrast = 0.29 + 0.09 * np.sin(1.1 * x + 0.74 * z) * np.cos(0.81 * y - 0.57 * z)
    return 0.5 + contrast * np.tanh(margin / 0.42)


def _phantom(seed, faint):
    rng = np.random.default_rng([seed, 347])
    centre = rng.uniform(-0.8, 0.8, 3)
    angles = [rng.uniform(32, 51), rng.uniform(-15, 15), rng.uniform(-90, 90)]
    axes = Rotation.from_euler("xyz", angles, degrees=True).as_matrix()

    def field(xyz):
        return _signal(*((xyz - centre) @ axes).T, faint)

    return field


def _grid(spacing, angles):
    shape = (27, 23, 9)
    affine = np.eye(4)
    affine[:3, :3] = Rotation.from_euler("xyz", angles, degrees=True).as_matrix() * spacing
    affine[:3, 3] = -affine[:3, :3] @ ((np.array(shape) - 1) / 2)
    return Volume(np.zeros(shape), affine)


def scene(seed, case):
    """Return reference, extra slabs, depth-first threefold truth and clean plane 4."""
    if case not in CASES:
        raise ValueError("Unknown challenge")
    faint = case.startswith("faint")
    field = _phantom(seed, faint)
    rng = np.random.default_rng([seed, 348])
    sigma = 0.046 if faint else 0.036

    def acquire(grid, width):
        centres = grid.index_to_patient(np.indices(grid.shape).reshape(3, -1).T)
        offset = 0.5 * width * grid.direction[:, 2]
        clean = sum(
            0.5 * w * field(centres + t * offset) for t, w in zip(_NODES, _WEIGHTS, strict=True)
        ).reshape(grid.shape)
        measured = clean + sigma * rng.standard_normal(grid.shape)
        return Slab(grid.with_data(measured), width, 1.0, sigma), clean

    main = _grid([0.82, 0.96, 3.3], [0, 0, 0])
    ref, clean = acquire(main, 2.65)
    others = []
    if case.endswith("oblique"):
        other = _grid([0.9, 1.02, 3.5], [59, -23, 17])
        others.append(acquire(other, 2.95)[0])

    shape = (*main.shape[:2], 3 * (main.shape[2] - 1) + 1)
    x, y, z = np.indices(shape).reshape(3, -1)
    points = main.index_to_patient(np.column_stack((x, y, z / 3)))
    truth = field(points).reshape(shape)
    return ref, others, np.moveaxis(truth, 2, 0), clean[:, :, 4]
