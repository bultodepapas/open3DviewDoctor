"""Invented five-lobed solid and paired band, blur and drift stacks in world XYZ mm."""

import numpy as np
from scipy.ndimage import gaussian_filter
from scipy.spatial.transform import Rotation
from scipy.special import ndtr
from shell_phantom import _VIEWS, _grid

_TILTS = ((-13, 8, 16), (11, -14, -7), (15, 9, -12))


def distance(seed, xyz):
    """Negative inside. Divide by the analytic slope for first-order surface distance."""
    points = np.asarray(xyz, dtype=float)
    if points.ndim != 2 or points.shape[1] != 3:
        raise ValueError("Expected N × 3 world coordinates")
    axes = np.array([8.9, 8.1, 6.8]) + np.random.default_rng(seed).uniform(-0.4, 0.4, 3)
    local = points / axes
    radius = np.linalg.norm(local, axis=1)
    unit = local / np.where(radius > 0, radius, 1)[:, None]
    # The fifth harmonic fades smoothly at the poles. |wave| <= 0.11, so
    # each ray has one crossing, at most 9.3 / 0.89 mm from the origin.
    v = unit[:, 0] + 1j * unit[:, 1]
    fourth = v**4
    wave = 0.11 * (fourth * v).real
    field = radius * (1 - wave) - 1
    grad = (1 + 4 * wave)[:, None] * unit
    grad[:, 0] -= 5 * 0.11 * fourth.real
    grad[:, 1] += 5 * 0.11 * fourth.imag
    slope = np.linalg.norm(grad / axes, axis=1)
    return field / np.where(radius > 0, slope, 1 / axes.min())


def label_map(seed):
    """Vary the amplitude and phase of the starting error on the 1 mm lattice."""
    shape = (35, 33, 31)
    xyz, affine = _grid(shape, (1, 1, 1), (0, 0, 0))
    x, y, z = xyz.T
    rng = np.random.default_rng([seed, 96])
    amplitude = rng.uniform(0.6, 1.1)
    phase = rng.uniform(0, 2 * np.pi)
    error = 0.7 * np.sin((x - y + z) / 5 + phase) + 0.45 * np.cos((x + 2 * y) / 7 - phase)
    return (distance(seed, xyz) < amplitude * error).reshape(shape).astype(np.uint8), affine


def scenarios(seed):
    """Share view geometry, signal bias and noise across the three conditions."""
    cases = {"rim": [], "fuzzy": [], "drift_only": []}
    for i, (shape, spacing, centre, contrast) in enumerate(_VIEWS):
        xyz, affine = _grid(shape, spacing, centre)
        rotation = Rotation.from_euler("xyz", _TILTS[i], degrees=True).as_matrix()
        xyz = (xyz - centre) @ rotation.T + centre
        affine[:3, :3] = rotation @ affine[:3, :3]
        affine[:3, 3] = xyz[0]

        # The target is the entrance to the opposite-contrast band at d = 0.
        # Integrate both materials at the same thick-slice midpoints.
        axis = np.argmax(spacing)
        solid, band = np.zeros((2, len(xyz)))
        for offset in (np.arange(8) + 0.5) / 8 - 0.5:
            d = distance(seed, xyz + offset * affine[:3, axis])
            inside = ndtr(-d / 0.25)
            solid += inside
            band += ndtr((1.25 - d) / 0.25) - inside

        x, y, z = xyz.T
        bias = 1 + 0.12 * np.sin((x - y) / 10 - i) + 0.07 * np.cos((y + z) / 12 + i)
        bias = bias.reshape(shape)
        rng = np.random.default_rng([seed, i, 97])
        background = 120 * bias + rng.normal(0, 4, shape)
        cases["drift_only"].append((background.astype(np.float32), affine.copy()))
        for name, signal, width in (("rim", solid - 0.85 * band, 0.45), ("fuzzy", solid, 1.1)):
            sigma = width / np.array(spacing)
            sigma[axis] = 0
            image = background + contrast * bias * gaussian_filter(signal.reshape(shape) / 8, sigma)
            cases[name].append((image.astype(np.float32), affine.copy()))
    return cases
