"""Tilted synthetic solid and matched stacks in world XYZ millimetres."""

import numpy as np
from scipy.ndimage import gaussian_filter
from scipy.spatial.transform import Rotation
from scipy.special import ndtr
from shell_phantom import _VIEWS, _grid

_FRAME = Rotation.from_euler("xyz", (19, -24, 31), degrees=True).as_matrix()
_SKEW = np.array([0.12, -0.09, 0.05])
_TILTS = ((9, -6, -11), (-5, 12, 7), (8, 10, -9))


def distance(seed, xyz):
    """Negative inside. Normalize by the analytic slope for first-order surface distance."""
    points = np.asarray(xyz, dtype=float)
    if points.ndim != 2 or points.shape[1] != 3:
        raise ValueError("Expected N × 3 world coordinates")
    axes = np.array([9.3, 7.9, 6.5]) + np.random.default_rng(seed).uniform(-0.35, 0.35, 3)
    q = (points @ _FRAME) / axes
    square = q * q
    s = square.sum(axis=1)
    # The fourth root is at least 0.6**0.25 * |q|, and |skew| < 0.16.
    # Their sum grows linearly along each ray and reaches 1 before 14 mm.
    radius = (0.4 * s**2 + 0.6 * (square * square).sum(axis=1)) ** 0.25
    field = radius + q @ _SKEW - 1
    grad = q * (0.4 * s[:, None] + 0.6 * square)
    grad = grad / np.where(radius > 0, radius**3, 1)[:, None] + _SKEW
    slope = np.linalg.norm(grad / axes, axis=1)
    return field / np.where(radius > 0, slope, 1 / axes.min())


def label_map(seed):
    """Offset the boundary with two smooth waves before rasterizing at 1 mm."""
    shape = (35, 33, 31)
    xyz, affine = _grid(shape, (1, 1, 1), (0, 0, 0))
    x, y, z = xyz.T
    phase = np.random.default_rng([seed, 94]).uniform(0, 2 * np.pi)
    offset = 0.75 * np.sin((x + z) / 4 + phase) + 0.4 * np.cos((y - z) / 3 - phase)
    return (distance(seed, xyz) < offset).reshape(shape).astype(np.uint8), affine


def scenarios(seed):
    """Pair clear and softer signals with their common drift and noise alone."""
    cases = {"tilt": [], "blur": [], "carrier": []}
    for i, (shape, spacing, centre, contrast) in enumerate(_VIEWS):
        xyz, affine = _grid(shape, spacing, centre)
        rotation = Rotation.from_euler("xyz", _TILTS[i], degrees=True).as_matrix()
        xyz = (xyz - centre) @ rotation.T + centre
        affine[:3, :3] = rotation @ affine[:3, :3]
        affine[:3, 3] = xyz[0]

        axis = np.argmax(spacing)
        fraction = np.zeros(len(xyz))
        for offset in (np.arange(8) + 0.5) / 8 - 0.5:
            sample = xyz + offset * affine[:3, axis]
            fraction += ndtr(-distance(seed, sample) / 0.25)
        fraction = fraction.reshape(shape) / 8

        x, y, z = xyz.T
        drift = 9 * np.sin((x + z) / 14 - i) + 5 * np.cos((y - z) / 11 + i)
        rng = np.random.default_rng([seed, i, 95])
        carrier = 120 + drift.reshape(shape) + rng.normal(0, 4, shape)
        cases["carrier"].append((carrier.astype(np.float32), affine.copy()))
        for key, width, gain in (("tilt", 0.45, 1.0), ("blur", 1.05, 0.38)):
            sigma = width / np.array(spacing)
            sigma[axis] = 0
            image = carrier + gain * contrast * gaussian_filter(fraction, sigma)
            cases[key].append((image.astype(np.float32), affine.copy()))
    return cases
