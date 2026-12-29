"""Analytic solids and grayscale challenges for a paired, multi-acquisition experiment."""

import numpy as np
from scipy.ndimage import gaussian_filter
from scipy.special import ndtr
from shell_phantom import _VIEWS, _grid, analytic_distance

SIGNAL = ("clean", "weak", "decoy", "offset", "magnitude", "ringing")
NULL = ("flat", "noise", "ramp")


def distance(seed, xyz):
    if seed % 2 == 0:
        return analytic_distance(seed, xyz)
    # A second, asymmetric warped ellipsoid. The field vanishes on its surface.
    x, y, z = xyz.T
    a, b, c = np.array([12, 8, 6.5]) + np.random.default_rng(seed).uniform(-0.5, 0.5, 3)
    u = x / a
    v = (y - 0.9 * np.sin(x / 4)) / b
    w = (z - 0.13 * y) / c
    radius = np.sqrt(u**2 + v**2 + w**2)
    grad = np.sqrt(
        (u / a - 0.225 * np.cos(x / 4) * v / b) ** 2 + (v / b - 0.13 * w / c) ** 2 + (w / c) ** 2
    )
    return (radius - 1) * radius / np.maximum(grad, 1e-8) - c * (radius < 1e-8)


def label_map(seed):
    size = (35, 33, 31)
    xyz, affine = _grid(size, (1, 1, 1), (0, 0, 0))
    x, y, z = xyz.T
    phase = np.random.default_rng([seed, 1]).uniform(0, 2 * np.pi)
    perturb = 0.72 * np.sin(y / 4 + phase) + 0.48 * np.sin((x + z) / 5 - phase)
    return (distance(seed, xyz) < perturb).reshape(size).astype("u1"), affine


def truncate(image, through):
    """Rectangular truncation of the two in-plane frequency axes."""
    axes = tuple(i for i in range(3) if i != through)
    spectrum = np.fft.fft2(image, axes=axes)
    for axis in axes:
        keep = np.abs(np.fft.fftfreq(image.shape[axis])) <= 0.26
        spectrum *= keep.reshape(tuple(-1 if j == axis else 1 for j in range(3)))
    return np.fft.ifft2(spectrum, axes=axes).real


def scenarios(seed):
    cases = {k: [] for k in SIGNAL + NULL}
    for index, (shape, spacing, centre, contrast) in enumerate(_VIEWS):
        xyz, affine = _grid(shape, spacing, centre)
        x, y, z = xyz.T
        axis = int(np.argmax(spacing))
        sigma = 0.50 / np.array(spacing)
        sigma[axis] = 0
        bias = (1 + 0.08 * np.sin(x / 12 + y / 22 + index) + 0.04 * np.cos(z / 10)).reshape(shape)
        rng = np.random.default_rng([seed, index, 54])
        noise = rng.normal(0, 4, shape)
        imag = rng.normal(0, 4, shape)

        def samples(loc, vector=affine[:3, axis]):
            offsets = (np.arange(8) + 0.5) / 8 - 0.5
            return np.stack([distance(seed, loc + t * vector) for t in offsets])

        def soften(values, shape=shape, sigma=sigma):
            return gaussian_filter(values.mean(0).reshape(shape), sigma)

        raw = samples(xyz)
        fill = soften(ndtr(-raw / 0.25))
        displaced = soften(ndtr(-samples(xyz - [0, 2.25, 0]) / 0.25)) if index == 2 else fill
        false_edge = soften(ndtr((raw - 2.0) / 0.25))
        sharp = ndtr(-raw / 0.12).mean(0).reshape(shape)
        signal = 5 + 10 * (fill if contrast > 0 else 1 - fill)
        # Rician magnitude is one controlled stress, not an assumption about the scanner.
        pixels = {
            "clean": (120 + contrast * fill) * bias + noise,
            "weak": (120 + 0.1 * contrast * fill) * bias + noise,
            "decoy": (120 + contrast * (fill + 1.6 * false_edge)) * bias + noise,
            "offset": (120 + contrast * displaced) * bias + noise,
            "magnitude": np.hypot(signal * bias + noise, imag),
            "ringing": truncate((120 + contrast * sharp) * bias, axis) + noise,
            "flat": np.full(shape, 120),
            "noise": 120 * bias + noise,
            "ramp": (100 + 2 * x - y + 0.8 * z).reshape(shape),
        }
        for key, value in pixels.items():
            cases[key].append((value.astype("f"), affine))
    return cases
