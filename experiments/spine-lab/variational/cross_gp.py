"""Local ordinary kriging of signed offsets in an anchor's tangent plane."""

import numpy as np


def _variogram(x, length):
    """Half the variance of a Matérn 3/2 increment across displacement x."""
    r = np.hypot(x[..., 0], x[..., 1]) * (np.sqrt(3) / length)
    return 0.35**2 * (1 - (1 + r) * np.exp(-r))


def _excess(y, noise, between, keep):
    """Inflate variance for offsets incompatible with at least half the row."""
    # Each contrast cancels the unknown intercept and any shared registration.
    # Include the zero self-contrast. With just two conflicting observations
    # both are suspect, so the upper median increases uncertainty for both.
    variance = noise[:, :, None] + noise[:, None, :] + 2 * between
    excess = (y[:, :, None] - y[:, None, :]) ** 2 - 2.5**2 * variance
    excess = np.where(keep[:, None, :], excess, np.inf)
    excess.sort(axis=2)
    middle = (keep.sum(1) // 2)[:, None, None]
    return np.maximum(0, np.take_along_axis(excess, middle, axis=2)[:, :, 0])


def _weights(error, keep):
    """Solve GLS on successively smaller supports to avoid extrapolation overshoot."""
    # E is the covariance of observations minus the latent anchor value.
    # On each support, w = E^-1 1 / (1' E^-1 1) minimizes w' E w for unit
    # weight sum. Prune negative weights and refit, a feasible approximation
    # to the inequality-constrained optimum. Each retry removes >=1 column.
    rows = np.arange(len(keep))
    raw = np.empty(keep.shape)
    eye = np.eye(keep.shape[1])
    while len(rows):
        matrix = np.where(keep[:, :, None] & keep[:, None, :], error[rows], eye)
        fit = np.linalg.solve(matrix, keep[..., None].astype(float))[:, :, 0]
        raw[rows] = fit
        retry = (fit < 0).any(axis=1)
        rows = rows[retry]
        keep = fit[retry] > 0
    precision = raw.sum(axis=1)
    return raw / precision[:, None], np.sqrt(1 / precision)


def predict(x, y, sd, group, *, length=4.0, registration=0.10):
    """Estimate latent offset and its model SD at each origin, both in mm.

    x has shape (anchors, samples, 2) in local tangent coordinates. y and
    sd have shape (anchors, samples). Discard nonfinite or nonpositive-SD
    samples. group is a vector of acquisition IDs, one per sample column.
    length is the Matérn scale and registration the SD of a shared additive
    error per acquisition. All distances and offsets are in mm.

    Uncertainty includes interpolation, observation and registration errors,
    conditional on the retained support and robust variance estimates. It is
    a model estimate, without calibration for selection. Empty rows give
    (0, 10) as a finite missing-data sentinel.
    """
    x, y, sd = (np.asarray(a, dtype=float) for a in (x, y, sd))
    group = np.asarray(group)
    if y.ndim != 2 or sd.shape != y.shape or x.shape != (*y.shape, 2):
        raise ValueError("Expected x (n,k,2) and matching y, sd (n,k)")
    n, k = y.shape
    if group.shape != (k,) or (k and not np.issubdtype(group.dtype, np.integer)):
        raise ValueError("Expected one integer acquisition ID per sample column")
    if not np.isfinite(length) or length <= 0 or not np.isfinite(registration) or registration < 0:
        raise ValueError("Require positive length and nonnegative registration, both finite")

    mu, unc = np.zeros(n), np.full(n, 10.0)
    valid = (sd > 0) & np.isfinite(sd) & np.isfinite(y) & np.isfinite(x).all(axis=2)
    rows = np.flatnonzero(valid.any(axis=1))
    shared = group[:, None] == group[None, :]
    diag = np.arange(k)
    for start in range(0, len(rows), 1024):
        idx = rows[start : start + 1024]
        keep = valid[idx]
        pos = np.where(keep[..., None], x[idx], 0)
        obs = np.where(keep, y[idx], 0)
        # Numerical floor keeps coincident samples positive definite.
        noise = np.maximum(np.where(keep, sd[idx], 0) ** 2, 1e-10)
        pair = _variogram(pos[:, :, None] - pos[:, None, :], length)
        anchor = _variogram(pos, length)
        error = anchor[:, :, None] + anchor[:, None, :] - pair + registration**2 * shared
        extra = _excess(obs, noise, pair + registration**2 * ~shared, keep)
        error[:, diag, diag] += noise + extra
        weights, unc[idx] = _weights(error, keep)
        mu[idx] = (weights * obs).sum(axis=1)
    return mu, unc
