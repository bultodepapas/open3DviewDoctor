"""Local model averaging for tangent charts from cross_read.observe."""

import numpy as np
from scipy.special import expit


def _fit(gram, rhs):
    """Flat intercept and independent unit Gaussian priors on the scaled coefficients."""
    size = gram.shape[-1]
    precision = gram + np.diag([0.0] + [1.0] * (size - 1))
    covariance = np.linalg.inv(precision)
    coef = (covariance @ rhs[..., None])[..., 0]
    # Noise, observation norm and the common flat-intercept constant cancel
    # in the evidence ratio. All regularized coefficients use normalized priors.
    score = 0.5 * ((coef * rhs).sum(1) - np.linalg.slogdet(precision)[1])
    return coef, covariance[:, 0, 0], score


def _estimate(block):
    active = block[..., 3] > 0
    u, v, y, sd, _ = np.where(active[..., None], block, 0).transpose(3, 0, 1, 2)
    r2 = u**2 + v**2
    # The chart includes an allowance for transporting a value as a constant.
    # Model the local trend here and retain a smaller residual transport term.
    native = np.sqrt(np.maximum(0.035**2, sd**2 - (0.018 * r2) ** 2))
    weight = active / (native**2 + (0.006 * r2) ** 2)

    # A quadratic averaged over an isotropic footprint adds width² tr(H)/2.
    # Use a bounded empirical width from nearby fit spread. This is a tuning
    # rule for the reader, not an estimate of a scanner's point spread function.
    distance = np.where(active, r2, np.inf)
    near = np.exp(-0.5 * (distance - distance.min((1, 2), keepdims=True)))
    local = (near * native).sum((1, 2)) / near.sum((1, 2))
    width2 = np.clip(1.3 * (local / 0.05) ** 2, 1.0, 2.2)[:, None, None] ** 2
    # The sqrt(2) factor gives a rotation-invariant Frobenius penalty on H.
    design = np.stack(
        (
            np.ones_like(u),
            0.10 * u,
            0.10 * v,
            0.05 * (u**2 + width2),
            0.05 * (v**2 + width2),
            0.05 * np.sqrt(2) * u * v,
        ),
        axis=-1,
    )
    # Marginalize a shared shift per stack (SD 0.04 mm) by a rank-one
    # inverse update in each block. Never assign separate shifts to its planes.
    xtw = (design * weight[..., None]).swapaxes(-1, -2)
    total = xtw.sum(-1)
    factor = total / (0.04**-2 + weight.sum(2))[..., None]
    xtw -= factor[..., None] * weight[:, :, None, :]
    gram = (xtw @ design).sum(1)
    rhs = (xtw @ y[..., None]).sum(1)[..., 0]

    plane, var0, score0 = _fit(gram[:, :3, :3], rhs[:, :3])
    quad, var1, score1 = _fit(gram, rhs)
    p = expit(score1 - score0)
    delta = quad[:, 0] - plane[:, 0]
    change = p * np.clip(delta, -0.70, 0.70)
    # Retain uncertainty from the uncapped fit and any clipping. Include
    # departures from a plane even if one model dominates the evidence.
    variance = (1 - p) * var0 + p * var1 + p * (1 - p) * delta**2
    residual = y - (design[..., :3] * plane[:, None, None, :]).sum(3)
    spread = (active * residual**2).sum((1, 2)) / np.maximum(active.sum((1, 2)) - 3, 1)
    return plane[:, 0] + change, np.sqrt(variance + (p * delta - change) ** 2 + spread)


def predict(samples):
    """Estimate the offset at each chart origin and an uncalibrated error scale in mm.

    Pass the same screened (sites, views, 3, 5) chart as for cross_read.predict.
    Screening and withholding the target plane are the caller's responsibility.
    SD zero means absent. Empty sites return (0, 10). A curvature correction
    can place the estimate beyond the range of the blurred observations.
    """
    samples = np.asarray(samples, dtype=float)
    if (
        samples.ndim != 4
        or samples.shape[2:] != (3, 5)
        or not np.isfinite(samples).all()
        or (samples[..., 3] < 0).any()
    ):
        raise ValueError("Invalid tangent chart")
    mu = np.zeros(len(samples))
    sd = np.full(len(samples), 10.0)
    rows = np.flatnonzero((samples[..., 3] > 0).any((1, 2)))
    for start in range(0, len(rows), 1024):
        ix = rows[start : start + 1024]
        mu[ix], sd[ix] = _estimate(samples[ix])
    return mu, sd
