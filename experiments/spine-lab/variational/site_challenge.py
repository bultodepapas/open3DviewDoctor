"""Two tilted acquisitions of independent synthetic planar sites, one site per slice."""

import numpy as np
from elastic import Slab
from scipy.spatial.transform import Rotation
from scipy.special import ndtr

from trasluz.core.volume import Volume

_NODES, _WEIGHTS = np.polynomial.legendre.leggauss(10)


def _average(distance, half, profile):
    """Average a profile across the slab projected onto the site's normal."""
    total = np.zeros_like(distance)
    for node, weight in zip(_NODES, _WEIGHTS, strict=True):
        total += weight * profile(distance + node * half)
    return total / 2


def _view(rng, sign, normal, truth, gap):
    n = len(truth)
    pitch = rng.uniform(0.50, 0.78, 2)
    thickness = rng.uniform(1.8, 2.9)
    spacing = np.r_[pitch, thickness + rng.uniform(0.1, 1.0)]
    angles = [sign * rng.uniform(12, 18), rng.uniform(-12, 12), rng.uniform(-180, 180)]
    axes = Rotation.from_euler("xyz", angles, degrees=True).as_matrix()
    frame = np.eye(4)
    frame[:3, :3] = axes * spacing

    # Leave at least 9 mm around each subpixel origin for both flanks.
    radius = np.ceil(9 / pitch + 0.5).astype(int)
    centre = (radius + rng.uniform(-0.5, 0.5, (n, 2))) * pitch
    dz = thickness * rng.uniform(-0.43, 0.43, n)
    points = np.column_stack([centre, spacing[2] * np.arange(n) - dz]) @ axes.T
    x = np.arange(2 * radius[0] + 1)[:, None, None] * pitch[0] - centre[:, 0]
    y = np.arange(2 * radius[1] + 1)[None, :, None] * pitch[1] - centre[:, 1]
    nx, ny, nz = (normal @ axes).T
    distance = x * nx + y * ny + dz * nz - truth
    half = nz * thickness / 2

    phase = rng.uniform(-np.pi, np.pi, n)
    bias = 150 + 7 * np.sin((x + 0.6 * y) / 6 + phase) + 4 * np.cos((y - 0.4 * x) / 4 - phase)
    noise = rng.uniform(3, 5)
    background = bias + rng.normal(0, noise, distance.shape)

    def sample(data):
        return Slab(Volume(data, frame), thickness, float(np.ptp(data)), noise), points, normal

    amplitude = sign * noise * rng.uniform(7, 13, n)
    width = rng.uniform(0.36, 0.62, n)
    broad = rng.uniform(0.88, 1.26, n)
    single = _average(distance, half, lambda d: ndtr(d / width))
    yield "single", sample(background + amplitude * single)
    yield (
        "soft",
        sample(background + amplitude * _average(distance, half, lambda d: ndtr(d / broad))),
    )
    yield "low", sample(background + sign * noise * rng.uniform(1.8, 4.5, n) * single)

    rival = _average(distance - gap, half, lambda d: ndtr(d / width))
    yield "layer", sample(background + amplitude * (single - rng.uniform(1.25, 1.95, n) * rival))

    # A damped oscillation about the same step. The overshoot and undershoot
    # are a ringing artifact, with no second material boundary.
    length = rng.uniform(0.8, 1.5, n)
    strength = rng.uniform(0.08, 0.18, n)

    def ripple(d):
        u = d / length
        return np.sin(np.pi * u) * np.exp(-0.5 * (u / 0.60) ** 2)

    yield (
        "echo",
        sample(background + amplitude * (single + strength * _average(distance, half, ripple))),
    )
    yield "blank", sample(background)


def scenes(seed, n=512):
    """Yield (case, ((slab, points, normal), ...), target offsets in mm or None).

    Site indices correspond across the two stacks, whose slice origins differ.
    Normals, target offsets and signed layer gaps are shared. Within each view
    the acquisitions reuse the same geometry, smooth bias and noise realization.
    """
    if n < 1:
        raise ValueError("Expected at least one site")
    rng = np.random.default_rng(seed)
    truth = rng.uniform(-0.80, 0.80, n)
    gap = rng.choice([-1, 1], n) * rng.uniform(0.4, 0.9, n)
    azimuth = rng.uniform(-np.pi, np.pi, n)
    z = rng.uniform(-0.32, 0.32, n)
    p = np.sqrt(1 - z**2)
    normal = np.column_stack([p * np.cos(azimuth), p * np.sin(azimuth), z])
    views = [
        _view(child, sign, normal, truth, gap)
        for child, sign in zip(rng.spawn(2), (1, -1), strict=True)
    ]
    for (key, first), (other, second) in zip(*views, strict=True):
        if key != other:
            raise ValueError("Unpaired site exposures")
        yield key, (first, second), None if key == "blank" else truth
