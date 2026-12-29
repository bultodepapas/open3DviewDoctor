"""Multiscale normal derivatives on native transects, independent of step fitting."""

import numpy as np
from elastic import CENTRES, SAMPLES, Evidence


def _kernel(width):
    """Gaussian average of first differences, calibrated in gray units per mm."""
    midpoint = (SAMPLES[:-1] + SAMPLES[1:]) / 2
    kernel = np.exp(-0.5 * ((midpoint[:, None] - CENTRES) / width) ** 2)
    return kernel / (np.sqrt(2 * np.pi) * width)


# Canny (1986), Mallat and Zhong (1992). In the short sampled interval we
# extend the intensity by constants, hence the differences by zeros.
_NARROW = (_kernel(0.65), _kernel(0.95))
_WIDE = (_kernel(0.80), _kernel(1.20))


def match(profiles, sigma, scale, noise, *, wide=False):
    """Prefer a persistent peak near the prior, irrespective of contrast polarity."""
    fine, coarse = _WIDE if wide else _NARROW
    y = np.mean(profiles, axis=1)
    diff = np.diff(y, axis=1)
    small, large = diff @ fine, diff @ coarse
    # Signed agreement between scales. Their product downweights isolated spikes.
    response = np.maximum(0, small * large)
    peak = response[:, 1:-1]
    maxima = (peak > response[:, :-2]) & (peak >= response[:, 2:])
    # For a Gaussian-blurred jump, multiply its peak slope by sqrt(2π)
    # times the effective width to estimate contrast. Approximate the two
    # filter widths by their mean. This ratio is not a calibrated SNR.
    width = np.hypot(sigma, 1.0 if wide else 0.80)
    strength = np.sqrt(peak) * (np.sqrt(2 * np.pi) * width)[:, None]
    floor = max(noise, 1e-12 * scale, np.finfo(float).eps)
    ratio = strength / floor
    eligible = maxima & (ratio > (1.05 if wide else 4))
    # Cap the contrast advantage of a distant rival. Require a 20% margin.
    score = np.where(eligible, np.minimum(ratio, 6) * np.exp(-(CENTRES[1:-1] ** 2) / 2), 0)
    i = np.arange(len(y))
    j = score.argmax(1) + 1
    best = score[i, j - 1]
    score[i, j - 1] = 0
    valid = (best > 1.2 * score.max(1)) & (j >= 2) & (j <= len(CENTRES) - 3)
    # Parabolic interpolation of the peak gives a sub-sample coordinate.
    a, b, c = response[i, j - 1], response[i, j], response[i, j + 1]
    offset = (c - a) / np.maximum(2 * b - a - c, floor**2 * 1e-12)
    pos = CENTRES[j] + 0.5 * (CENTRES[1] - CENTRES[0]) * np.clip(offset, -1, 1)
    if not wide:
        slopes = np.einsum("ijk,ik->ij", np.diff(profiles, axis=2), fine[:, j].T)
        valid &= (slopes * np.sign(small[i, j])[:, None] > 0.25 * floor).sum(1) >= 2
        opposite = -small * np.sign(small[i, j])[:, None]
        k = opposite.argmax(1)
        # Subtracting overlapping Gaussian lobes pushes their extrema apart.
        # Apply a bounded empirical correction toward a substantial opposite
        # lobe. Abstain if both lie in the search and the prior is distant.
        near = opposite[i, k] > np.maximum(0.20 * np.abs(small[i, j]), floor)
        pos += near * np.sign(CENTRES[k] - pos) * np.minimum(0.29 * width, 0.35)
        valid &= ~(near & (np.abs(CENTRES[k]) <= 1.5) & (np.abs(pos) > 0.60))
    # A ramp also has a maximum on finite support. Require local concentration.
    total = (y[:, -1] - y[:, 0]) / np.ptp(SAMPLES)
    valid &= np.abs(small[i, j]) > 1.2 * np.abs(total)
    if wide:
        # Weak signals need consistent changes across the two lateral halves.
        change = profiles[:, :, -3:].mean(2) - profiles[:, :, :3].mean(2)
        sign = np.sign(large[i, j])
        valid &= change[:, :4].mean(1) * sign > 0.5 * floor
        valid &= change[:, -4:].mean(1) * sign > 0.5 * floor
        valid &= np.ptp(y, axis=1) < 4 * floor
    weight = np.minimum(0.8 if wide else 1, ratio[i, j - 1] / (2 if wide else 7))
    return Evidence(np.where(valid, pos, 0), np.where(valid, weight, 0))
