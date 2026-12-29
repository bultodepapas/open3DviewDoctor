"""Paired error comparisons for independent synthetic seeds with repeated stresses."""

import numpy as np
from scipy.stats import binomtest


def _interval(before, after):
    """Resample whole pairs, conditioning on positive baseline error in each draw."""
    rng = np.random.default_rng(0)
    reductions = np.empty(20_000)
    filled = 0
    while filled < len(reductions):
        size = min(1024, len(reductions) - filled)
        indices = rng.integers(len(before), size=(size, len(before)))
        old = before[indices].mean(axis=1)
        new = after[indices].mean(axis=1)
        valid = old > 0
        count = int(valid.sum())
        reductions[filled : filled + count] = 100 * (1 - new[valid] / old[valid])
        filled += count
    return np.percentile(reductions, [2.5, 97.5]).tolist()


def summarize(before, after):
    """Compare matched (seed, stress) matrices of finite nonnegative errors.

    Average stresses equally within each seed. Reduction = 100 (1 - mean(after)
    / mean(before)). The 95% percentile interval uses 20,000 paired seed draws
    with replacement, holding stresses fixed. A zero baseline mean is undefined.
    The interval describes seed variation only and can be coarse for small n.

    The exact two-sided sign test uses P(win | non-tie) = 1/2. Differences
    within 1e-10 of zero count as ties. With no non-ties we report p = 1.
    """
    old, new = np.asarray(before), np.asarray(after)
    if old.ndim != 2 or not old.size or old.shape != new.shape:
        raise ValueError("Expected matching nonempty seed by stress matrices")
    for matrix in (old, new):
        if matrix.dtype.kind not in "iuf" or not np.isfinite(matrix).all() or (matrix < 0).any():
            raise ValueError("Errors must be finite, real and nonnegative")

    try:
        with np.errstate(over="raise", invalid="raise", divide="raise"):
            old = old.mean(axis=1, dtype=float)
            new = new.mean(axis=1, dtype=float)
            baseline, candidate = old.mean(), new.mean()
            if baseline == 0:
                raise ValueError("Reduction is undefined for zero mean baseline error")
            reduction = 100 * (1 - candidate / baseline)
            interval = _interval(old, new)
    except FloatingPointError as exc:
        raise ValueError("Error summary exceeds the floating-point range") from exc

    differences = old - new
    wins = int((differences > 1e-10).sum())
    losses = int((differences < -1e-10).sum())
    trials = wins + losses
    return {
        "before": float(baseline),
        "after": float(candidate),
        "reduction_pct": float(reduction),
        "ci95_pct": interval,
        "wins": wins,
        "ties": len(old) - trials,
        "losses": losses,
        "p_sign": float(binomtest(wins, trials).pvalue) if trials else 1.0,
        "n": len(old),
    }
