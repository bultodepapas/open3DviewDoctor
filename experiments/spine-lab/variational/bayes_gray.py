"""Model averaging for signed intensity changes along a surface normal.

This experiment adapts the conjugate regression calculations of Liang et al.
(https://doi.org/10.1198/016214507000001337). Short perpendicular profiles and
the risk of contamination from nearby edges are discussed for MR images in
https://pmc.ncbi.nlm.nih.gov/articles/PMC4706083/. The priors, interpolation
discount and abstention rules below are engineering choices for synthetic tests.
"""

import numpy as np
from elastic import CENTRES, SAMPLES, Evidence
from scipy.special import ndtr

# Coarser two-edge search over the whole transect, including the outer guards.
_LEFT, _RIGHT = np.triu_indices(len(SAMPLES), k=4)
_RAMP = SAMPLES / np.linalg.norm(SAMPLES)


def _evidence(explained, total, rank):
    """Factor vs constant after integrating coefficients and residual variance.

    Work in the mean-free subspace with a g-prior on slopes. Use eight effective
    residual coordinates for the 16 centred, interpolated samples. The scaled
    inverse chi-square variance prior contributes six more degrees of freedom.
    """
    g = 100
    fraction = np.clip(explained / total, 0, 1)
    return (1 + g) ** (-rank / 2) * (1 - fraction * g / (1 + g)) ** -7


def _atoms(sigma, centres):
    x = ndtr((SAMPLES - centres[:, None]) / sigma[:, None, None])
    x -= x.mean(axis=2, keepdims=True)
    return x / np.maximum(np.linalg.norm(x, axis=2, keepdims=True), 1e-12)


def _pairs(y, sigma, total):
    """Marginalise both unknown signed jumps, retaining ambiguous alternatives."""
    x = _atoms(sigma, SAMPLES)
    xy = np.einsum("ijk,ik->ij", x, y)
    a, b = xy[:, _LEFT], xy[:, _RIGHT]
    gram = x @ x.transpose(0, 2, 1)
    rho = gram[:, _LEFT, _RIGHT]
    explained = a**2 + (b - rho * a) ** 2 / np.maximum(1 - rho**2, 1e-12)
    mass = _evidence(explained, total[:, None], 2) / (10 * len(_LEFT))
    # The starting surface selects the nearer transition. Leave the membership
    # uncertain when the two distances are similar. Both signs remain possible.
    prior = np.exp(-0.5 * (SAMPLES / 0.6) ** 2)
    p = prior[_LEFT] / (prior[_LEFT] + prior[_RIGHT])
    return mass, p


def _fit(y, sigma, std, wide):
    """Use the first two location moments conditional on a transition."""
    total = np.einsum("ij,ij->i", y, y) + 6 * std**2
    drift = _evidence((y @ _RAMP) ** 2, total, 1)
    proj = np.einsum("ijk,ik->ij", _atoms(sigma, CENTRES), y)
    single = _evidence(proj**2, total[:, None], 1) / len(CENTRES)
    pair, p = _pairs(y, sigma, total)

    # Relative prior masses 1, 1, 1, 0.1 for constant, drift, one step and two steps.
    mass = single.sum(1) + pair.sum(1)
    support = mass / (mass + 1 + drift)

    def moment(k):
        target = p * SAMPLES[_LEFT] ** k + (1 - p) * SAMPLES[_RIGHT] ** k
        return (single @ CENTRES**k + pair @ target) / mass

    shift = moment(1)
    var = np.maximum(moment(2) - shift**2, 0)
    valid = (support > (0.30 if wide else 0.50)) & (var < 0.55**2) & (np.abs(shift) < 1.5)
    weight = support / (1 + var / 0.8**2)
    return np.where(valid, shift, 0), np.where(valid, weight, 0)


def match(profiles, sigma, scale, noise, *, wide=False):
    """Return a model-averaged shift and bounded, uncalibrated support weight."""
    result = Evidence(np.zeros(len(profiles)), np.zeros(len(profiles)))
    if scale <= 0 or not len(profiles):
        return result
    if wide:
        # Rescue only weak transitions corroborated across the transect bundle.
        pooled = np.sort(profiles, axis=1)[:, 1:-1].mean(1)
        slopes = profiles[:, :, -3:].mean(2) - profiles[:, :, :3].mean(2)
        directed = slopes * np.sign((pooled - pooled.mean(1, keepdims=True)) @ _RAMP)[:, None]
        valid = (directed > 0).sum(1) >= 7
        valid &= np.minimum(directed[:, :4].mean(1), directed[:, -4:].mean(1)) > noise * 0.65
        valid &= np.ptp(pooled, axis=1) < 3.8 * noise
    else:
        pooled = np.median(profiles, axis=1)
        valid = np.ptp(pooled, axis=1) > 2.6 * noise

    # Keep the pair dictionary bounded even if called outside elastic.observe.
    use = np.flatnonzero(valid)
    for start in range(0, len(use), 2048):
        ids = use[start : start + 2048]
        block = pooled[ids]
        scatter = np.median(np.abs(profiles[ids] - block[:, None]), axis=(1, 2))
        std = np.maximum(noise, scatter) * (0.25 if wide else 0.55)
        std = np.maximum(std, 1e-8 * scale)
        y = (block - block.mean(1, keepdims=True)) / np.sqrt(2)
        result.shift[ids], result.weight[ids] = _fit(y, sigma[ids], std, wide)
    return result
