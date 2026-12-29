"""Synthetic quartic saddle sampled by three oblique stacks in world XYZ mm."""

import numpy as np
from scipy.ndimage import gaussian_filter
from scipy.spatial.transform import Rotation
from scipy.special import ndtr
from shell_phantom import _VIEWS, _grid

SIGNAL = ("saddle", "artifact")
NULL = ("empty_saddle",)
_TILTS = ((10, -12, 19), (-14, 11, -9), (18, 7, -16))


def distance(seed, xyz):
    """Negative inside, with unit gradient at the unique crossing of each ray."""
    points = np.asarray(xyz, dtype=float)
    if points.ndim != 2 or points.shape[1] != 3:
        raise ValueError("Expected N × 3 world coordinates")
    a, b, c = np.array([9.1, 7.9, 6.7]) + np.random.default_rng(seed).uniform(-0.35, 0.35, 3)
    x, y, z = points.T
    x, y, z = x / a, y / b, z / c
    xx, yy, zz = x * x, y * y, z * z
    # Q = x⁴ + z⁴ - 0.88 x²z² + y⁴ + 1.6 y²(x² + z²) is positive off the origin.
    # Opposing curvatures at the z pole form a saddle. The y ends are blunt.
    u = xx + 0.8 * yy - 0.44 * zz
    v = yy + 0.8 * (xx + zz)
    w = zz + 0.8 * yy - 0.44 * xx
    radius = np.sqrt(np.sqrt(xx * u + yy * v + zz * w))
    # The slope of Q^(1/4) is constant along each ray. At zero use the y ray.
    norm = np.sqrt((x * u / a) ** 2 + (y * v / b) ** 2 + (z * w / c) ** 2)
    scale = np.divide(radius**3, norm, out=np.full_like(norm, b), where=norm > 0)
    return (radius - 1) * scale


def label_map(seed):
    """Share a small, smooth initialization error across all three conditions."""
    shape = (35, 33, 31)
    xyz, affine = _grid(shape, (1, 1, 1), (0, 0, 0))
    x, y, z = xyz.T
    phase = np.random.default_rng([seed, 334]).uniform(0, 2 * np.pi)
    error = 0.57 * np.cos((x - z) / 4 + phase) + 0.31 * np.sin((y + z) / 3 - phase)
    return (distance(seed, xyz) < error).reshape(shape).astype(np.uint8), affine


def _fill(seed, xyz, axes, spacing, shape):
    axis = np.argmax(spacing)
    fill = np.zeros(len(xyz))
    for t in (np.arange(8) + 0.5) / 8 - 0.5:
        fill += ndtr(-distance(seed, xyz + t * axes[:, axis]) / 0.25)
    sigma = 0.52 / np.array(spacing)
    sigma[axis] = 0
    return gaussian_filter(fill.reshape(shape) / 8, sigma)


def scenarios(seed):
    """Pair gain, background and noise. Only the third stack moves in artifact."""
    cases = {key: [] for key in SIGNAL + NULL}
    for i, (shape, spacing, centre, contrast) in enumerate(_VIEWS):
        rng = np.random.default_rng([seed, i, 335])
        angles = _TILTS[i] + rng.uniform(-5, 5, 3)
        rotation = Rotation.from_euler("xyz", angles, degrees=True).as_matrix()
        xyz, affine = _grid(shape, spacing, centre)
        xyz = (xyz - centre) @ rotation.T + centre
        axes = affine[:3, :3] = rotation @ affine[:3, :3]
        affine[:3, 3] = xyz[0]

        x, y, z = xyz.T
        gain = (1 + 0.16 * np.cos((x - y) / 6 + i) + 0.09 * np.sin(z / 5)).reshape(shape)
        noise = (5 + 2 * np.sin((y + z) / 5 - i)).reshape(shape)
        background = 120 * gain + noise * rng.standard_normal(shape)
        cases["empty_saddle"].append((background.astype(np.float32), affine.copy()))
        fill = _fill(seed, xyz, axes, spacing, shape)
        cases["saddle"].append(
            ((background + contrast * gain * fill).astype(np.float32), affine.copy())
        )
        if i == 2:
            # Hide a two-pixel in-plane registration error from the stated affine.
            fill = _fill(seed, xyz - 2 * axes[:, 1], axes, spacing, shape)
        cases["artifact"].append(
            ((background + contrast * gain * fill).astype(np.float32), affine.copy())
        )
    return cases
