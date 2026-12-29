"""Noise-adaptive reconstruction of scalar contrast on weave's physical grid."""

import numpy as np
import weave
from scipy.sparse import csr_matrix


def _noise(data):
    """Estimate noise only from retained planes, independently of Slab metadata."""
    # The second difference of independent noise has variance 6 sigma^2.
    estimates = [np.median(np.abs(np.diff(data, n=2, axis=i))) for i in (1, 2)]
    sigma = np.mean(estimates) / (0.67449 * np.sqrt(6))
    return float(np.clip(sigma, 0.005, 0.10))


def _contrast(observed, projected, gain, bias):
    """Refine the admitted view's affine transfer with robust inverse regression.

    Interpolation compresses the reference range. Regress the observed rays on
    their smoother projections, then invert, so unresolved variation in the rays
    does not enter the slope denominator as predictor variance. Limit the change
    relative to the percentile fit and retain that fit if regression is unstable.
    """
    original = gain, bias
    for _ in range(6):
        residual = gain * observed + bias - projected
        scale = 1.5 * max(float(np.median(np.abs(residual))), 1.0e-5)
        weight = 1 / (1 + (residual / scale) ** 2)
        centre = np.average(projected, weights=weight)
        offset = np.average(observed, weights=weight)
        x = projected - centre
        wx = weight * x
        variance = float(wx @ x)
        covariance = float(wx @ (observed - offset))
        if variance <= 1.0e-8 or covariance <= 0:
            return original
        gain = variance / covariance
        if not original[0] / 1.5 <= gain <= original[0] * 1.5:
            return original
        bias = float(centre) - gain * float(offset)
    return gain, bias


def _intersections(image, others, affine, initial, cross):
    """Use weave's complete rays and alignment gate before refining contrast."""
    blocks = []
    support = np.zeros_like(initial)
    if not cross:
        return blocks, support
    m, w, h = initial.shape
    for view in others:
        axis = view.image.direction[:, 2]
        if abs(axis @ image.direction[:, 2]) > 0.80:
            continue
        group = list(weave.rays(view, affine, (w, h, m)))
        if not group:
            continue
        ys = np.concatenate([y for _, y in group])
        if not np.isfinite(ys).all():
            raise ValueError("Invalid intersecting intensity")
        approx = np.concatenate([b @ initial.ravel() for b, _ in group])
        fit = weave.transfer(ys, approx)
        if fit is None:
            continue
        gain, bias, reliability = fit
        if not weave.aligned(group, gain * ys + bias - approx, initial, axis, affine):
            continue
        gain, bias = _contrast(ys, approx, gain, bias)
        weight = cross * reliability
        for b, y in group:
            blocks.append((b, gain * y + bias, weight))
            support += (b.T @ np.full(len(y), weight, dtype="f")).reshape(initial.shape)
    return blocks, support


def _edges(pitches, depth_weight):
    """Adjacent voxel pairs, counted once, with physical difference coefficients."""
    for axis, pitch in enumerate(pitches):
        low = tuple(slice(None, -1) if j == axis else slice(None) for j in range(3))
        high = tuple(slice(1, None) if j == axis else slice(None) for j in range(3))
        yield low, high, float((depth_weight if axis == 0 else 1.0) / (2 * pitch**2))


def _regularize(x, edges, sigma, grad, mass):
    """Add the gradient and a diagonal curvature bound for the local surrogate.

    At each voxel let q = 0.01^2 + half the sum of squared forward and
    backward physical slopes. The penalty is 3/4 sigma^(4/3) q^(1/3).
    Its tangent in q bounds it above. Both endpoints contribute to a pair's
    weight, and (a-b)^2 <= 2(a^2+b^2) gives its diagonal bound.
    """
    conductance = np.full_like(x, 0.01**2)
    for low, high, coefficient in edges:
        change = x[high] - x[low]
        change *= change
        change *= coefficient
        conductance[low] += change
        conductance[high] += change
    np.divide(sigma**2, conductance, out=conductance)
    np.power(conductance, 2 / 3, out=conductance)
    conductance *= 0.5
    for low, high, coefficient in edges:
        weight = conductance[low] + conductance[high]
        weight *= coefficient
        flow = x[high] - x[low]
        flow *= weight
        grad[low] -= flow
        grad[high] += flow
        weight *= 2
        mass[low] += weight
        mass[high] += weight


def _solve(initial, data, r, support, blocks, pitches, iterations):
    """Fixed-budget extrapolated steps on successively reweighted quadratics."""
    sigma = _noise(data)
    # Without an intersecting view, the depth direction remains undersampled.
    edges = tuple(_edges(pitches, 1.0 if blocks else 3.0))
    anchor = 0.005
    depth = initial.shape[0]
    target = data.reshape(len(data), -1)
    ref_mass = r.sum(axis=0).A1[:, None, None]
    previous = initial.copy()
    x = initial.copy()
    for k in range(iterations):
        # Extrapolation is heuristic for this nonconvex prior. Keep the output
        # within the same display range as weave at every step.
        if k:
            momentum = k / (k + 3)
            previous *= -momentum
            previous += (1 + momentum) * x
            x, previous = previous, x
        residual = r @ x.reshape(depth, -1) - target
        grad = (r.T @ residual).reshape(x.shape)
        grad += anchor * (x - initial)
        # Every exposure row sums to one, so its adjoint mass bounds curvature.
        mass = ref_mass + support + anchor
        for b, y, confidence in blocks:
            err = b @ x.ravel() - y
            grad += (b.T @ (confidence * np.clip(err, -0.105, 0.105))).reshape(x.shape)
        _regularize(x, edges, sigma, grad, mass)
        x -= grad / mass
        np.clip(x, -0.08, 1.08, out=x)
    return x


def reconstruct(reference, others, *, factor=3, hidden=(), iterations=12, cross=1.0):
    """Fuse same-polarity stacks on the reference grid, subdividing its depth.

    As in weave, supply reference intensities on an approximately unit range.
    Select any upstream scaling independently of omitted planes. The returned
    prediction integrates the estimate over each original slab, including omissions.
    """
    image = reference.image
    w, h, d = image.shape
    hide = np.atleast_1d(hidden)
    if (
        not isinstance(factor, int)
        or factor < 2
        or min(w, h, d) < 3
        or not isinstance(iterations, int)
        or iterations < 1
        or not np.isfinite(cross)
        or cross < 0
        or hide.ndim != 1
        or (hide.size and (hide.dtype.kind not in "iu" or hide.min() <= 0 or hide.max() >= d - 1))
    ):
        raise ValueError("Need bracketing reference planes and a positive refinement factor")
    keep = np.ones(d, bool)
    keep[hide.astype(int)] = False
    kept = np.flatnonzero(keep)
    data = np.ascontiguousarray(image.data[:, :, kept].transpose(2, 0, 1), dtype="f")
    if not np.isfinite(data).all():
        raise ValueError("Invalid acquired intensity")
    affine = image.affine.copy()
    affine[:3, 2] /= factor
    depth = (d - 1) * factor + 1
    z = np.arange(depth) / factor
    j = np.clip(np.searchsorted(kept, z), 1, len(kept) - 1)
    t = ((z - kept[j - 1]) / (kept[j] - kept[j - 1])).astype("f")[:, None, None]
    initial = (1 - t) * data[j - 1] + t * data[j]
    op = weave.exposure(d, factor, reference.thickness / image.spacing[2])
    blocks, support = _intersections(image, others, affine, initial, float(cross))
    pitches = np.linalg.norm(affine[:3, :3], axis=0)[[2, 0, 1]]
    x = _solve(initial, data, csr_matrix(op[keep]), support, blocks, pitches, iterations)
    if not np.isfinite(x).all():
        raise ValueError("Nonfinite volume")
    prediction = (csr_matrix(op) @ x.reshape(depth, -1)).reshape(d, w, h)
    return weave.Result(
        *(np.moveaxis(v, 0, -1) for v in (initial, x, support > 1.0e-6)),
        affine,
        np.moveaxis(prediction, 0, -1),
    )
