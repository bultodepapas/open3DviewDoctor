"""Synthetic rounded crest, localized competing layer and no-edge control in world XYZ mm."""

import numpy as np
from scipy.ndimage import gaussian_filter
from scipy.spatial.transform import Rotation
from scipy.special import ndtr
from shell_phantom import _VIEWS, _grid

_TILTS = ((-7, 14, 12), (16, -10, -14), (-13, 18, -8))


def distance(seed, xyz):
    """Negative inside a displaced ellipsoid. First-order signed distance near its surface."""
    points = np.asarray(xyz, dtype=float)
    if points.ndim != 2 or points.shape[1] != 3:
        raise ValueError("Expected N × 3 world coordinates")
    a, b, c = np.array([9.65, 8.15, 6.85]) + np.random.default_rng(seed).uniform(-0.35, 0.35, 3)
    x, y, z = (points / (a, b, c)).T
    # Shift the z profile down near x = 0, forming a crest below and a recess above.
    # At radius 1 the radial derivative times ray length is 1 - w*shift*(1+t)
    # with t = (x/0.30)². This is >= 1 - 0.48/sqrt(e) > 0, so every ray exits once.
    shift = 0.24 * np.exp(-0.5 * (x / 0.30) ** 2)
    w = z + shift
    radius = np.sqrt(x**2 + y**2 + w**2)
    dx = (x - w * shift * x / 0.30**2) / a
    slope = np.sqrt(dx**2 + (y / b) ** 2 + (w / c) ** 2)
    scale = np.divide(radius, slope, out=np.full_like(radius, c), where=slope > 0)
    return (radius - 1) * scale


def label_map(seed):
    """Perturb the starting boundary with two smooth waves on the 1 mm label grid."""
    shape = (35, 33, 31)
    xyz, affine = _grid(shape, (1, 1, 1), (0, 0, 0))
    x, y, z = xyz.T
    phase = np.random.default_rng([seed, 110]).uniform(0, 2 * np.pi)
    offset = 0.7 * np.cos((y + z) / 4 + phase) + 0.45 * np.sin((x - z) / 5 - phase)
    return (distance(seed, xyz) < offset).reshape(shape).astype(np.uint8), affine


def scenarios(seed):
    """Pair the same tilted views, blur, nonlinear receive bias and noise across conditions."""
    cases = {"crest": [], "shadow": [], "bias_only": []}
    for i, (shape, spacing, centre, contrast) in enumerate(_VIEWS):
        xyz, affine = _grid(shape, spacing, centre)
        rotation = Rotation.from_euler("xyz", _TILTS[i], degrees=True).as_matrix()
        xyz = (xyz - centre) @ rotation.T + centre
        affine[:3, :3] = rotation @ affine[:3, :3]
        affine[:3, 3] = xyz[0]

        # Midpoint integration through each thick slice. Only shadow has the
        # additional exterior layer, tapered smoothly to zero across 0 < y < 4 mm.
        axis = np.argmax(spacing)
        solid, layer = np.zeros((2, len(xyz)))
        for offset in (np.arange(8) + 0.5) / 8 - 0.5:
            sample = xyz + offset * affine[:3, axis]
            d = distance(seed, sample)
            solid += ndtr(-d / 0.25)
            u = np.clip(sample[:, 1] / 4, 0, 1)
            taper = u**2 * (3 - 2 * u)
            layer += taper * (ndtr((2.75 - d) / 0.25) - ndtr((1.4 - d) / 0.25))

        x, y, z = xyz.T
        bias = 1 + 0.11 * np.sin((x - 0.6 * z) / 10 + i) + 0.08 * np.cos((y + 0.4 * x) / 9 - i)
        bias = bias.reshape(shape)
        rng = np.random.default_rng([seed, i, 111])
        background = 120 * bias + rng.normal(0, 3.5, shape)
        cases["bias_only"].append((background.astype(np.float32), affine.copy()))
        sigma = 0.75 / np.array(spacing)
        sigma[axis] = 0
        for name, signal in (("crest", solid), ("shadow", solid + 1.2 * layer)):
            fill = gaussian_filter(signal.reshape(shape) / 8, sigma)
            image = background + contrast * bias * fill
            cases[name].append((image.astype(np.float32), affine.copy()))
    return cases
