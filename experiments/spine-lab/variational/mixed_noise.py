"""Distinguish large low-frequency drift from correlated texture by mixed differences."""

from dataclasses import replace

import numpy as np
from guard_gray import conservative
from stress_gray import long_lag


def mixed(data, lag=2):
    """The checkerboard difference cancels any additive row and column terms."""
    if lag < 1 or lag >= min(data.shape[:2]):
        raise ValueError("Invalid difference lag")
    a = data.astype(float, copy=False)
    delta = a[lag:, lag:] - a[:-lag, lag:] - a[lag:, :-lag] + a[:-lag, :-lag]
    return float(np.median(np.abs(delta)) / (2 * 0.67449))


def adaptive(view):
    standard, pool = conservative(view)
    if pool or view.noise <= 0 or long_lag(view).noise < 2 * view.noise:
        return standard
    second = mixed(view.image.data)
    if not (0.8 * view.noise <= second <= 1.3 * view.noise):
        return standard
    # A large first difference alone can reflect bias. Keep a conservative
    # floor, with the long-lag estimate clipped by the mixed difference.
    floor = max(view.noise, second)
    return replace(view, noise=min(long_lag(view).noise, 1.25 * floor))
