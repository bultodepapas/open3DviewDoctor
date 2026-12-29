"""Independent synthetic challenge in world XYZ millimetres, with paired image noise."""

import numpy as np
from scipy.ndimage import gaussian_filter
from scipy.spatial.transform import Rotation
from scipy.special import ndtr
from shell_phantom import _VIEWS, _grid

_CENTRES = ((-4.4, -0.9, 0.8), (4.5, -0.6, -1.0), (1.1, 4.2, 1.2))
_TILTS = ((4, -12, 9), (-7, 13, -6), (14, -9, 3))


def distance(seed, xyz):
    """Negative inside a smooth union of three lobes. First-order distance near its surface."""
    points = np.asarray(xyz, dtype=float)
    if points.ndim != 2 or points.shape[1] != 3:
        raise ValueError("Expected N × 3 world coordinates")
    radii = np.array([7.3, 6.7, 4.8]) + np.random.default_rng(seed).uniform(-0.4, 0.4, 3)
    width = 3.0
    for i, centre in enumerate(_CENTRES):
        delta = points - centre
        length = np.linalg.norm(delta, axis=1)
        d = length - radii[i]
        normal = delta / np.maximum(length[:, None], 1e-12)
        if i == 0:
            field, grad = d, normal
            continue
        # Quadratic smooth minimum and its exact gradient across the blend.
        weight = np.clip(0.5 + (d - field) / (2 * width), 0, 1)
        field = d + weight * (field - d) - width * weight * (1 - weight)
        grad = normal + weight[:, None] * (grad - normal)
    # Limit the correction deep inside where opposing normals can cancel.
    return field / np.maximum(np.linalg.norm(grad, axis=1), 0.5)


def label_map(seed):
    """Rasterize a biased boundary on the same 1 mm label lattice as gray_phantom."""
    shape = (35, 33, 31)
    xyz, affine = _grid(shape, (1, 1, 1), (0, 0, 0))
    x, y, z = xyz.T
    phase = np.random.default_rng([seed, 3]).uniform(0, 2 * np.pi)
    bias = 0.15 + 0.65 * np.cos(z / 3 + phase) + 0.4 * np.sin((x - y) / 4 - phase)
    return (distance(seed, xyz) < bias).reshape(shape).astype(np.uint8), affine


def scenarios(seed):
    """Tilt the stacks about their centres. Add a nearby curved sheet or omit all signal."""
    cases = {"oblique": [], "competing": [], "null": []}
    for i, (shape, spacing, centre, contrast) in enumerate(_VIEWS):
        xyz, affine = _grid(shape, spacing, centre)
        rotation = Rotation.from_euler("xyz", _TILTS[i], degrees=True).as_matrix()
        xyz = (xyz - centre) @ rotation.T + centre
        affine[:3, :3] = rotation @ affine[:3, :3]
        affine[:3, 3] = xyz[0]

        axis = np.argmax(spacing)
        sigma = 0.5 / np.array(spacing)
        sigma[axis] = 0
        solid = np.zeros(len(xyz))
        sheet = np.zeros(len(xyz))
        for offset in (np.arange(8) + 0.5) / 8 - 0.5:
            sample = xyz + offset * affine[:3, axis]
            solid += ndtr(-distance(seed, sample) / 0.25)
            x, _, z = sample.T
            height = z - (9.1 + 0.02 * x**2)
            sheet += ndtr(height / 0.25) - ndtr((height - 2.3) / 0.25)
        solid = gaussian_filter(solid.reshape(shape) / 8, sigma)
        sheet = gaussian_filter(sheet.reshape(shape) / 8, sigma)

        # Independent of the shape, with smooth drift and correlated in-plane noise.
        rng = np.random.default_rng([seed, i, 91])
        x, y, z = xyz.T
        drift = 8 * np.sin((x + y) / 12 + i) + 4 * np.cos(z / 8)
        texture = gaussian_filter(rng.normal(size=shape), 1.5 * sigma)
        background = 120 + drift.reshape(shape) + 3 * texture / texture.std()
        background += rng.normal(0, 2.5, shape)
        for key, signal in (("oblique", solid), ("competing", solid + 1.4 * sheet), ("null", 0)):
            image = background + contrast * signal
            cases[key].append((image.astype(np.float32), affine.copy()))
    return cases
