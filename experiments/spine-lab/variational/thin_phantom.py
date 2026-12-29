"""Invented notched ridge and paired, locally confusable edges in world XYZ mm."""

import numpy as np
from scipy.ndimage import gaussian_filter
from scipy.spatial.transform import Rotation
from scipy.special import ndtr
from shell_phantom import _VIEWS, _grid

_TILTS = ((14, 9, -12), (-11, 17, 7), (8, -16, 13))
_GAINS = (1.40, 1.65, 1.20)


def distance(seed, xyz):
    """Negative inside. Normalize by the analytic slope at each ray's surface crossing."""
    points = np.asarray(xyz, dtype=float)
    if points.ndim != 2 or points.shape[1] != 3:
        raise ValueError("Expected N × 3 world coordinates")
    axes = np.array([9.25, 8.05, 6.9]) + np.random.default_rng(seed).uniform(-0.35, 0.35, 3)
    local = points / axes
    radius = np.linalg.norm(local, axis=1)
    unit = local / np.where(radius > 0, radius, 1)[:, None]
    unit[radius == 0, 2] = 1  # Use the central notch direction at the origin.
    x, y, z = unit.T

    # A ridge following x = 0.38 y² fades toward the lower pole. A narrow
    # cut interrupts it. Each ray crosses once at a scaled radius in [0.89, 1.24].
    across = x - 0.38 * y**2
    ridge = np.exp(-0.5 * (across / 0.21) ** 2)
    cut = 0.35 * np.exp(-0.5 * (y / 0.23) ** 2)
    fade = (1 + z) ** 2 / 4
    relief = ridge * (0.24 - cut) * fade
    target = 1 + relief

    # For field r - R(u), u = local/r, project dR/du onto the sphere's
    # tangent plane and divide by r = R before converting to world units.
    dx = -relief * across / 0.21**2
    dy = -0.76 * y * dx + ridge * fade * cut * y / 0.23**2
    dz = ridge * (0.24 - cut) * (1 + z) / 2
    grad = np.column_stack((dx, dy, dz))
    tangent = grad - unit * (x * dx + y * dy + z * dz)[:, None]
    slope = np.linalg.norm((unit - tangent / target[:, None]) / axes, axis=1)
    return (radius - target) / slope


def label_map(seed):
    """Perturb the boundary with two smooth waves on the common 1 mm lattice."""
    shape = (35, 33, 31)
    xyz, affine = _grid(shape, (1, 1, 1), (0, 0, 0))
    x, y, z = xyz.T
    phase = np.random.default_rng([seed, 120]).uniform(0, 2 * np.pi)
    error = 0.70 * np.sin((x + z) / 5 + phase) + 0.42 * np.cos((y - 0.5 * x) / 4 - phase)
    return (distance(seed, xyz) < error).reshape(shape).astype(np.uint8), affine


def scenarios(seed):
    """Keep geometry, bias and noise paired. Only twin has a second, opposing step."""
    cases = {"sheet": [], "twin": [], "dimming": []}
    for i, (shape, spacing, centre, contrast) in enumerate(_VIEWS):
        xyz, affine = _grid(shape, spacing, centre)
        rotation = Rotation.from_euler("xyz", _TILTS[i], degrees=True).as_matrix()
        xyz = (xyz - centre) @ rotation.T + centre
        affine[:3, :3] = rotation @ affine[:3, :3]
        affine[:3, 3] = xyz[0]

        # Integrate both steps through each thick slice. The rival rises
        # 0.5–0.9 mm outside the target in field coordinates, fading out below the ridge.
        axis = np.argmax(spacing)
        solid, rival = np.zeros((2, len(xyz)))
        for offset in (np.arange(8) + 0.5) / 8 - 0.5:
            sample = xyz + offset * affine[:3, axis]
            d = distance(seed, sample)
            gap = 0.70 + 0.20 * np.sin(sample[:, 1] / 3)
            u = np.clip((sample[:, 2] + 2) / 6, 0, 1)
            taper = u**2 * (3 - 2 * u)
            solid += ndtr(-d / 0.25)
            rival += taper * ndtr((d - gap) / 0.25)

        x, y, z = xyz.T
        bias = 1 + 0.09 * np.sin((x + y) / 8 + i) + 0.06 * np.cos((2 * z - x) / 15 - i)
        bias = bias.reshape(shape)
        rng = np.random.default_rng([seed, i, 121])
        background = 120 * bias + rng.normal(0, 3.5, shape)
        cases["dimming"].append((background.astype(np.float32), affine.copy()))
        sigma = 0.55 / np.array(spacing)
        sigma[axis] = 0
        for name, signal in (("sheet", solid), ("twin", solid + _GAINS[i] * rival)):
            fill = gaussian_filter(signal.reshape(shape) / 8, sigma)
            image = background + contrast * bias * fill
            cases[name].append((image.astype(np.float32), affine.copy()))
    return cases
