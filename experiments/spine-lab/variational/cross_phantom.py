"""Synthetic displaced sheets sampled on three native grids in world millimetres."""

import numpy as np
from elastic import Slab
from scipy.ndimage import gaussian_filter1d
from scipy.special import ndtr

from trasluz.core.volume import Volume

SIGNAL = ("smooth", "curved", "kink", "offset", "blur")
NULL = ("blank", "noise")
# Slice normal angle from +z towards +y, in-plane row spacing, pitch, signed contrast.
_VIEWS = ((0, 0.60, 3.0, 80), (90, 0.65, 2.8, -70), (40, 0.60, 3.3, 90))
_DX = 0.60
_WIDTH = 25
_THICKNESS = 2.5


def _surface(name, y, z, params):
    """Boundary x relative to the anchor. Every deformation vanishes at y=z=0."""
    target, slope_y, slope_z, sign, tilt, phase = params
    x = target + slope_y * y + slope_z * z
    u = z + tilt * y
    if name == "curved":
        x += sign * 0.55 * (1 - np.cos(u / 2))
    if name == "kink":
        # A displaced crease crosses the neighbourhood of the missing slice.
        x += sign * 1.15 * (np.exp(-abs(phase)) - np.exp(-abs(u + phase)))
    return x


def _render(seed, index, name, points, params):
    angle, dy, pitch, contrast = _VIEWS[index]
    s, c = np.sin(np.deg2rad(angle)), np.cos(np.deg2rad(angle))
    affine = np.eye(4)
    affine[:3, :3] = [[_DX, 0, 0], [0, c * dy, s * pitch], [0, -s * dy, c * pitch]]
    affine[:3, 3] = -affine[:3, :3] @ [_WIDTH // 2, 9, 3]
    shape = (len(points) * _WIDTH, 19, 7)
    sigma, noise = (0.78, 10.0) if name == "blur" else (0.36, 3.5)
    # Known noise and nominal contrast are identical for ordinary signal and noise-only.
    rng = np.random.default_rng([seed, index, 119])
    data = 120 + rng.normal(0, noise, shape)
    if name == "blank":
        data.fill(120)
        noise = 0.0
    if name in SIGNAL:
        # Independent patches tiled along x. Work in local coordinates to keep the
        # blur inside each patch. The through-plane grid is never interpolated.
        x = np.arange(shape[0]).reshape(-1, _WIDTH) * _DX + affine[0, 3] - points[:, :1]
        row = (np.arange(19)[:, None] - 9) * dy
        depth = (np.arange(7) - 3) * pitch
        shift = 0.45 if name == "offset" and index == 2 else 0.0
        fill = np.zeros((len(points), _WIDTH, 19, 7))
        for t in (np.arange(8) + 0.5) / 8 - 0.5:
            d = depth + t * _THICKNESS
            y = c * row + s * d - points[:, 1, None, None]
            z = -s * row + c * d
            edge = _surface(name, y, z, params) + shift
            # Gaussian in x integrated analytically, eight midpoints across the slab.
            fill += ndtr((x[:, :, None, None] - edge[:, None]) / sigma)
        data += contrast * gaussian_filter1d(fill.reshape(shape) / 8, sigma / dy, axis=1)
    return Slab(Volume(data.astype(np.float32), affine), _THICKNESS, abs(contrast), noise)


def scenes(seed, n=256):
    """Yield paired cases. The caller withholds k=3 of view zero before estimation."""
    if n < 1:
        raise ValueError("Expected at least one patch")
    rng = np.random.default_rng(seed)
    points = np.zeros((n, 3))
    points[:, 0] = np.arange(n) * _WIDTH * _DX + rng.uniform(-_DX / 2, _DX / 2, n)
    points[:, 1] = rng.uniform(-2.5, 2.5, n)
    normals = np.zeros_like(points)
    normals[:, 0] = 1
    truth = rng.uniform(-1.15, 1.15, n)
    params = np.stack(
        (
            truth,
            rng.uniform(-0.13, 0.13, n),
            rng.uniform(-0.16, 0.16, n),
            rng.choice([-1, 1], n),
            rng.uniform(-0.8, 0.8, n),
            rng.uniform(-0.4, 0.4, n),
        )
    )[:, :, None, None]
    for name in SIGNAL + NULL:
        views = tuple(_render(seed, i, name, points, params) for i in range(3))
        yield name, views, points.copy(), normals.copy(), truth.copy() if name in SIGNAL else None
