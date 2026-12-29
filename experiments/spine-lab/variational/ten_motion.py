"""Two displacement models for interpolating between retained native planes."""

import numpy as np
from scipy.ndimage import gaussian_filter, map_coordinates


def _inverse(cdf, q):
    """Quantile of a strictly positive piecewise constant density on unit cells."""
    offsets = 2.0 * np.arange(len(q))[:, None]
    i = np.searchsorted((cdf + offsets).ravel(), q + offsets, side="right")
    i = np.minimum(i - 1, (np.arange(len(q))[:, None] + 1) * cdf.shape[1] - 2)
    knots = cdf.ravel()
    return (
        i - np.arange(len(q))[:, None] * cdf.shape[1] + (q - knots[i]) / (knots[i + 1] - knots[i])
    )


def _lines(a, b, times):
    """Exact 1-D monotone displacement interpolation, with linearly varying total mass."""
    if np.any(a <= 0) or np.any(b <= 0) or a.shape != b.shape or a.ndim != 2:
        raise ValueError("Expected positive paired lines")

    def cumulative(values):
        integrals = np.pad(values.cumsum(1, dtype=float), ((0, 0), (1, 0)))
        return integrals / integrals[:, -1:], integrals[:, -1:]

    left, s = cumulative(a)
    right, r = cumulative(b)
    # On the union of CDF knots each quantile is affine. Inverting the
    # interpolated quantile at cell boundaries yields mass without splat blur.
    q = np.sort(np.concatenate([left, right], axis=1), axis=1)
    x = _inverse(left, q)
    y = _inverse(right, q)
    cells = np.arange(a.shape[1] + 1, dtype=float)
    for t in times:
        k = (1 - t) * x + t * y
        f = np.array(
            [np.interp(cells, points, values) for points, values in zip(k, q, strict=True)]
        )
        yield np.diff(f, axis=1) * ((1 - t) * s + t * r)


def transport_pair(a, b, times):
    """Average two coordinate directions and complementary bright/dark densities."""
    result = np.zeros((len(times), *a.shape), dtype=float)
    for sign, offset in ((1.0, 0.09), (-1.0, 1.09)):
        for axis in (0, 1):
            x = np.moveaxis(offset + sign * a, axis, 0)
            y = np.moveaxis(offset + sign * b, axis, 0)
            for i, estimate in enumerate(_lines(x, y, times)):
                result[i] += sign * 0.25 * (np.moveaxis(estimate, 0, axis) - offset)
    return result


def _warp(image, grid, shift):
    return map_coordinates(image, grid + shift, order=1, mode="nearest")


def flow_pair(a, b, times, spacing, gap, noise):
    """Symmetric Lucas-Kanade increments on two smoothing scales, in physical units."""
    pitch = spacing[:, None, None]
    grid = np.indices(a.shape, dtype=np.float32)
    flow = np.zeros_like(grid)
    for width in (1.15, 0.52):
        start, end = (gaussian_filter(v, width / spacing) for v in (a, b))
        for _ in range(2):
            left = _warp(start, grid, -0.5 * flow)
            right = _warp(end, grid, 0.5 * flow)
            gx, gy = np.gradient(0.5 * (left + right), *spacing)
            diff = left - right
            w = 1 / (1 + (diff / (0.15 + noise)) ** 2)

            def pool(value, w=w, width=width):
                return gaussian_filter(value * w, (width + 0.45) / spacing)

            ridge = (0.018 + noise * 0.32) ** 2
            m = pool(gx**2) + ridge
            n = pool(gy**2) + ridge
            c = pool(gx * gy)
            u, v = pool(gx * diff), pool(gy * diff)
            delta = np.stack([n * u - c * v, m * v - c * u]) / (m * n - c * c)
            flow += 0.80 * delta / pitch
            length = np.linalg.norm(flow * pitch, axis=0)
            flow /= np.maximum(1, length / min(gap, 4.0))
    result = []
    for t in times:
        left = _warp(a, grid, -t * flow)
        right = _warp(b, grid, (1 - t) * flow)
        result.append((1 - t) * left + t * right)
    return result


def _moving(p, kind, amount):
    target = p.pilot.copy()
    for i, j in zip(p.indices[:-1], p.indices[1:], strict=True):
        times = np.arange(1, j - i) / (j - i)
        a, b = p.pilot[i], p.pilot[j]
        if kind == "flow":
            candidates = flow_pair(a, b, times, p.spacing[1:], (j - i) * p.spacing[0], p.sigma)
        else:
            candidates = transport_pair(a, b, times)
        for k, x in enumerate(candidates, i + 1):
            # Reduced weight when a measured transverse acquisition covers the voxel.
            weight = amount * np.where(p.coverage[k], 0.35, 1.0)
            residual = x - target[k]
            target[k] += weight * residual / (1 + (residual / 0.14) ** 2)
    # Proximal correction constrained by both sets of actual measurements.
    energy = sum(g * g for g in np.gradient(p.pilot))
    gain = energy / (energy + (0.07 + 2 * p.sigma) ** 2)
    target = p.pilot + gain * (target - p.pilot)
    x = target.copy()
    for _ in range(3):
        x -= gain**2 * (p.gradient(x) + 0.28 * (x - target)) / (p.bound + 0.28)
        np.clip(x, -0.08, 1.08, out=x)
    return x


def transport(p):
    return _moving(p, "transport", 0.50)


def flow(p):
    return _moving(p, "flow", 0.50)


MODELS = {"transport": transport, "flow": flow}
