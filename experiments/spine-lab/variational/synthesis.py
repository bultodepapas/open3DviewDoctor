"""Local differential corrections on the shared measurement grid."""

import numpy as np
import synthesis_variant
from scipy.ndimage import convolve1d, gaussian_filter


def differential(x, scale, pitch, sigma):
    """Return smoothed local features in units of the median pitch."""
    widths = scale / pitch

    def blur(x):
        return gaussian_filter(x, widths)

    mean = blur(x)
    second = blur(x * x)
    sd2 = np.maximum(0, second - mean**2)
    skew = (blur(x * x * x) - 3 * second * mean + 2 * mean**3) / (sd2 + (sigma + 0.04) ** 2)
    skew[sd2 < 1e-6] = 0
    grad = np.gradient(mean, *pitch)
    energy = sum(g * g for g in grad)
    lap = np.zeros_like(x)
    normal = np.zeros_like(x)
    for i in range(3):
        d2 = convolve1d(mean, [1, -2, 1], axis=i) / float(pitch[i] ** 2)
        lap += d2
        normal += d2 * grad[i] ** 2
        for j in range(i):
            normal += 2 * grad[i] * grad[j] * np.gradient(grad[i], pitch[j], axis=j)
    normal /= energy + (0.035 + sigma) ** 2
    return (x - mean, skew, lap, normal)


def basis(p, c):
    x = c["adaptive"]
    pitch = p.spacing / np.median(p.spacing)
    sigma = float(p.sigma)
    energy = sum(g * g for g in np.gradient(x, *pitch))
    gate = energy / (energy + (0.10 + sigma) ** 2)
    base = (
        synthesis_variant.solve(p, c) - x,
        c["mixture"] - x,
        c["tensor"] - x,
        p.pilot - x,
        p.gradient(x) / p.bound,
    )
    small = differential(x, 0.56, pitch, sigma)
    broad = differential(x, 1.06, pitch, sigma)
    # Additional interaction terms distinguish observed rays from weakly sampled gaps.
    mass = p.retained.sum(axis=0).A1[:, None, None]
    full = mass + sum(
        ((a.T @ np.full(len(y), w, dtype="f")).reshape(x.shape) for a, y, w in p.blocks),
        start=np.zeros_like(x),
    )
    depth = np.gradient(x, pitch[0], axis=0) ** 2 / (energy + (0.05 + sigma) ** 2)
    signal = energy / (energy + (0.035 + sigma) ** 2)
    for v in base + small + broad:
        yield v
        yield v * gate
    for m in (1.0 / (1.0 + full * 6.0), depth, signal):
        for v in base + small + broad:
            yield m * v


def correction(p, c, weights):
    change = np.zeros_like(p.pilot)
    for w, term in zip(weights, basis(p, c), strict=True):
        change += float(w) * term
    return change


def limit(p, x):
    widths = 0.78 / (p.spacing / np.median(p.spacing))
    mu = gaussian_filter(x, widths)
    sd = np.sqrt(np.maximum(0, gaussian_filter(x * x, widths) - mu * mu))
    return np.minimum(0.08, 0.32 * sd)


def refine(p, anchor, delta, cap, strength, step):
    """Project the correction into its box and shrink its observable component."""
    lo = np.maximum(-cap, -0.08 - anchor)
    hi = np.minimum(cap, 1.08 - anchor)
    d = np.clip(strength * delta, lo, hi)
    if step:
        # Projected descent on the Bregman divergence of the acquisition loss.
        gradient = p.gradient(anchor + d) - p.gradient(anchor)
        d = np.clip(d - (step / p.bound) * gradient, lo, hi)
    # Retained slab averages may change by at most 0.4 estimated noise RMS.
    observed = p.retained @ d.reshape(len(d), -1)
    rms = np.sqrt(np.mean(observed**2, dtype=np.float64))
    if rms > 0:
        d *= min(1.0, 0.4 * p.sigma / rms)
    out = anchor + d
    if not np.isfinite(out).all() or out.min() < -0.080001 or out.max() > 1.080001:
        raise ValueError("Invalid corrected signal")
    return out
