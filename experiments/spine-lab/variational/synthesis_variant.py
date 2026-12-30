"""Experimental scalar reconstruction using bounded local contrast and slab residuals."""

import numpy as np
from scipy.ndimage import gaussian_filter, maximum_filter, minimum_filter


def solve(p, candidates):
    """Refine the adaptive mixture/tensor estimate on the same depth-first grid.

    The tensor field sets a fixed gate. Pooling squared slopes gives a transition
    band wider than the gradient peak, including both shoulders of an edge.
    Gaussian widths are in units of the median lattice pitch.
    """
    pitch = p.spacing / np.median(p.spacing)
    guide = gaussian_filter(candidates["tensor"], 0.5 / pitch)
    energy = gaussian_filter(sum(g * g for g in np.gradient(guide, *pitch)), 0.8 / pitch)
    gate = np.sqrt(energy / (energy + (0.07 + 0.7 * float(p.sigma)) ** 2))

    x = candidates["adaptive"]
    smooth = gaussian_filter(x, 0.6 / pitch)
    low = minimum_filter(smooth, size=5)
    span = maximum_filter(smooth, size=5) - low
    for _ in range(3):
        # The cubic pushes intensities toward nearby plateaus. It vanishes
        # outside the fixed local interval and at its midpoint.
        t = np.clip((x - low) / (span + 1.0e-8), 0, 1)
        contrast = (2 * t - 1) * t * (1 - t) * span
        # Gate on both sides of the filter to limit noise leaking from flat
        # areas. Only retained slabs and accepted cross-rays enter the gradient.
        residual = gaussian_filter(gate * p.gradient(x), 0.65 / pitch)
        update = gate * (0.25 * gate * contrast - 0.5 * residual / p.bound)
        x = np.clip(x + update, -0.08, 1.08)
    return x
