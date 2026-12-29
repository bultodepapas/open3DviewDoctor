"""Synthetic tetrahedral solid and paired competing edges in world XYZ millimetres."""

import numpy as np
from scipy.ndimage import gaussian_filter
from scipy.special import ndtr
from shell_phantom import _VIEWS, _grid


def distance(seed, xyz):
    """Negative inside. Gradient normalization gives first-order distance at the zero set."""
    points = np.asarray(xyz, dtype=float)
    if points.ndim != 2 or points.shape[1] != 3:
        raise ValueError("Expected N × 3 world coordinates")
    axes = np.array([9.2, 8.1, 7.3]) + np.random.default_rng(seed).uniform(-0.45, 0.45, 3)
    local = points / axes
    radius = np.linalg.norm(local, axis=1)
    direction = local / np.where(radius > 0, radius, 1)[:, None]
    x, y, z = direction.T
    # |xyz| <= 1/(3 sqrt(3)) on the unit sphere, so each ray crosses exactly once.
    cubic = 1.15 * x * y * z
    field = radius * (1 + cubic) - 1
    grad = direction * (1 - 2 * cubic)[:, None] + 1.15 * np.column_stack((y * z, z * x, x * y))
    slope = np.linalg.norm(grad / axes, axis=1)
    return field / np.where(radius > 0, slope, 1 / axes.min())


def label_map(seed):
    """Translate the solid by 0.9 mm in a seeded direction before rasterizing."""
    shape = (35, 33, 31)
    xyz, affine = _grid(shape, (1, 1, 1), (0, 0, 0))
    direction = np.random.default_rng([seed, 72]).normal(size=3)
    shift = 0.9 * direction / np.linalg.norm(direction)
    labels = distance(seed, xyz - shift) < 0
    return labels.reshape(shape).astype(np.uint8), affine


def scenarios(seed):
    """Vary only the outer edge offset between near and far. Empty omits both edges."""
    cases = {"near": [], "far": [], "empty": []}
    for i, (shape, spacing, centre, contrast) in enumerate(_VIEWS):
        xyz, affine = _grid(shape, spacing, centre)
        axis = np.argmax(spacing)
        sigma = 0.5 / np.array(spacing)
        sigma[axis] = 0
        near, far = np.zeros((2, len(xyz)))
        for offset in (np.arange(8) + 0.5) / 8 - 0.5:
            sample = xyz + offset * affine[:3, axis]
            d = distance(seed, sample)
            x, y, z = sample.T
            ripple = 0.45 * np.sin((x + z) / 4 - y / 7)
            strength = 1.18 + 0.32 * np.cos(y / 3 + (x - z) / 6)
            solid = ndtr(-d / 0.25)
            near += solid + strength * ndtr((d - 1.1 - ripple) / 0.25)
            far += solid + strength * ndtr((d - 2.9 - ripple) / 0.25)

        rng = np.random.default_rng([seed, i, 73])
        x, y, z = xyz.T
        bias = 7 * np.cos((x - y) / 14 + i) + 5 * np.sin((y + z) / 10)
        background = 120 + bias.reshape(shape) + rng.normal(0, 3.5, shape)
        cases["empty"].append((background.astype(np.float32), affine.copy()))
        for name, signal in (("near", near), ("far", far)):
            filtered = gaussian_filter(signal.reshape(shape) / 8, sigma)
            image = background + contrast * filtered
            cases[name].append((image.astype(np.float32), affine.copy()))
    return cases
