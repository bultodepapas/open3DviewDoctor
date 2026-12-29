"""Exact paired sign flips for a family of correlated synthetic error metrics."""

from fractions import Fraction
from math import lcm

import numpy as np


def _integer_differences(before, after):
    """Clear a column's denominators without changing its standardized statistic."""
    differences = [
        Fraction(*a.as_integer_ratio()) - Fraction(*b.as_integer_ratio())
        for a, b in zip(before, after)
    ]
    scale = lcm(*(d.denominator for d in differences))
    return [int(d * scale) for d in differences]


def simultaneous(before, after):
    """Return raw and single-step family-wise p-values for seed by metric errors.

    Under the null, the joint vector of null differences within each independent
    seed must be symmetric about zero. Flip the entire row together to retain
    dependence across metrics. Enumerate all 2**n flips, counting ties in the
    two-sided tail of abs(sum(d)) / sqrt(sum(d**2)). Zero differences stay in
    the enumeration. An all-zero column has statistic zero and both p-values 1.
    """
    old, new = np.asarray(before), np.asarray(after)
    if old.ndim != 2 or not old.size or old.shape != new.shape or len(old) > 16:
        raise ValueError("Expected matching nonempty seed by metric matrices with up to 16 seeds")
    for matrix in (old, new):
        if matrix.dtype.kind not in "iuf" or not np.isfinite(matrix).all() or (matrix < 0).any():
            raise ValueError("Errors must be finite, real and nonnegative")

    n = len(old)
    columns = [_integer_differences(a, b) for a, b in zip(old.T.tolist(), new.T.tolist())]
    # Compare squared statistics on one integer scale so even extreme values
    # and ties across different metrics require no floating-point tolerance.
    norms_squared = [sum(d * d for d in column) or 1 for column in columns]
    common = lcm(*norms_squared)
    maxima = [0] * (2**n)
    observed, p_raw = [], []
    for column, norm in zip(columns, norms_squared):
        # Identical ordering in every column pairs flips by seed. Index 0
        # always represents the observed signs.
        sums = [0]
        for d in column:
            sums = [s + d for s in sums] + [s - d for s in sums]
        scale = common // norm
        scores = [s * s * scale for s in sums]
        observed.append(scores[0])
        p_raw.append(sum(s >= scores[0] for s in scores) / len(scores))
        maxima = [max(m, s) for m, s in zip(maxima, scores)]

    p_max = [sum(m >= threshold for m in maxima) / len(maxima) for threshold in observed]
    return {"n": n, "p_raw": p_raw, "p_max": p_max}
