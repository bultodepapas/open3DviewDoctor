"""Paired synthetic low-contrast, magnitude and no-interface stacks in world XYZ mm."""

import numpy as np
from scipy.ndimage import gaussian_filter
from scipy.spatial.transform import Rotation
from scipy.special import ndtr
from shell_phantom import _VIEWS, _grid

_TILTS = ((-8, 11, 6), (12, -7, -13), (-11, -12, 8))


def distance(seed, xyz):
    """First-order signed distance to a bent, sheared ellipsoid. Negative inside."""
    points = np.asarray(xyz, dtype=float)
    if points.ndim != 2 or points.shape[1] != 3:
        raise ValueError("Expected N × 3 world coordinates")
    a, b, c = np.array([10.2, 8.4, 6.8]) + np.random.default_rng(seed).uniform(-0.4, 0.4, 3)
    u, y, z = (points / (a, b, c)).T
    v = y - 0.30 * u**2
    w = z + 0.18 * u - 0.20 * y**2
    radius = np.sqrt(u**2 + v**2 + w**2)
    # At radius 1 the outward radial derivative times ray length is
    # 1 - 0.30*u²*v - 0.20*y²*w > 0 since |y| <= 1.30. Each ray crosses once.
    dx = (u - 0.60 * u * v + 0.18 * w) / a
    dy = (v - 0.40 * y * w) / b
    dz = w / c
    norm = np.sqrt(dx**2 + dy**2 + dz**2)
    return (radius - 1) * np.divide(radius, norm, out=np.full_like(radius, c), where=norm > 0)


def label_map(seed):
    """Sample a smooth, spatially varying starting error on the common label grid."""
    shape = (35, 33, 31)
    xyz, affine = _grid(shape, (1, 1, 1), (0, 0, 0))
    x, y, z = xyz.T
    phase = np.random.default_rng([seed, 80]).uniform(0, 2 * np.pi)
    offset = 0.70 * np.sin((x + y) / 5 + phase) + 0.45 * np.cos((z - x) / 4 - phase)
    return (distance(seed, xyz) < offset).reshape(shape).astype(np.uint8), affine


def scenarios(seed):
    """Share geometry, receive bias and the signal-axis noise draw across each triplet."""
    cases = {"faint": [], "coils": [], "blank": []}
    for i, (shape, spacing, centre, contrast) in enumerate(_VIEWS):
        xyz, affine = _grid(shape, spacing, centre)
        rotation = Rotation.from_euler("xyz", _TILTS[i], degrees=True).as_matrix()
        xyz = (xyz - centre) @ rotation.T + centre
        affine[:3, :3] = rotation @ affine[:3, :3]
        affine[:3, 3] = xyz[0]

        axis = np.argmax(spacing)
        sigma = 0.50 / np.array(spacing)
        sigma[axis] = 0
        fraction = np.zeros(len(xyz))
        for offset in (np.arange(8) + 0.5) / 8 - 0.5:
            sample = xyz + offset * affine[:3, axis]
            fraction += ndtr(-distance(seed, sample) / 0.25)
        fill = gaussian_filter(fraction.reshape(shape) / 8, sigma)

        x, y, z = xyz.T
        bias = 1 + 0.10 * np.sin((x - z) / 13 + i) + 0.05 * np.cos((x + y) / 11)
        bias = bias.reshape(shape)
        rng = np.random.default_rng([seed, i, 81])
        noise_sd = 4.0
        blank = 4 * noise_sd * bias + rng.normal(0, noise_sd, shape)
        faint = blank + np.sign(contrast) * 2.5 * noise_sd * bias * fill
        # Four independent complex channels, combined by root sum of squares.
        # Rotate the eight real components onto the signal axis. The remaining
        # seven contain only independent Gaussian noise with the same variance.
        coils = np.sqrt(faint**2 + noise_sd**2 * rng.chisquare(7, shape))
        for name, image in (("faint", faint), ("coils", coils), ("blank", blank)):
            cases[name].append((image.astype(np.float32), affine.copy()))
    return cases
