"""V22X. Compare the observed signal with a locally blurred assembly."""

import numpy as np
from protocol22 import GROUPS
from scipy import ndimage as ndi


def _fit(image, labels, fixed):
    """Estimate blur and class intensities from local section anchors."""
    group = np.zeros(256, np.uint8)
    for i, keys in enumerate(GROUPS, 1):
        group[list(keys)] = i
    classes = group[labels]
    samples = classes[fixed]
    target = image[fixed]
    counts = np.bincount(samples, minlength=len(GROUPS) + 1)
    if min(counts[0], counts[2]) < 30 or not np.isfinite(image).all():
        return None
    levels = np.full(len(counts), np.median(target))
    for i in np.flatnonzero(counts):
        levels[i] = np.median(target[samples == i])
    contrast = levels[2] - levels[0]
    if abs(contrast) <= 1e-6:
        return None
    observed = (image - levels[0]) / contrast
    levels = (levels - levels[0]) / contrast
    target = observed[fixed]
    best = np.inf
    model = None
    # Fit corrections to robust medians, shrinking sparse groups towards their
    # initial estimates. Rank blur candidates by median absolute anchor error.
    for sigma in (0.4, 0.6, 0.8, 1.0, 1.25, 1.6):
        matrix = np.column_stack(
            [
                ndi.gaussian_filter((classes == i).astype(np.float32), sigma)[fixed]
                for i in np.flatnonzero(counts >= 30)
            ]
        )
        use = counts >= 30
        error = target - ndi.gaussian_filter(levels[classes], sigma)[fixed]
        adjustment = np.linalg.solve(matrix.T @ matrix + 5 * np.eye(use.sum()), matrix.T @ error)
        residual = error - matrix @ adjustment
        loss = np.median(np.abs(residual))
        if loss < best:
            best = loss
            fitted = levels.copy()
            fitted[use] += adjustment
            model = sigma, fitted
    sigma, fitted = model
    delta = fitted[2] - fitted[0]
    if delta <= 6 * best or sigma >= 1.0:
        return None
    expected = ndi.gaussian_filter(fitted[classes], sigma)
    residual = (observed - expected) / delta
    # A coherent residual along the predicted gradient suggests displacement.
    gradient = np.column_stack([g[fixed] for g in np.gradient(expected)]) / delta
    shift, _, rank, _ = np.linalg.lstsq(gradient, residual[fixed], rcond=None)
    if rank < 3 or np.linalg.norm(shift) > 0.45:
        return None
    return residual, sigma, best / delta


def refine(obs, key, current):
    original = current == key
    if obs.xfill is None:
        return original, {"decision": "abstain", "reason": "missing crossing sections"}
    box = tuple(slice(max(0, int(a.min()) - 5), int(a.max()) + 6) for a in np.where(original))
    labels = current[box]
    disc = original[box]
    fixed = obs.fixed[box]
    fit = _fit(obs.image[box], labels, fixed)
    if fit is None:
        return original, {"decision": "abstain", "reason": "unreliable edge fit"}
    residual, sigma, noise = fit
    # Suppress edits near local contradictions even after the global shift test.
    conflict = ndi.maximum_filter(fixed & (abs(residual) > max(0.45, 4 * noise)), size=5)
    # Match the residual to the fitted blur and combine it with local occupancy.
    # Both faces and the rim compete only against empty space in a one-cell band.
    soft = ndi.gaussian_filter(disc.astype(float), 0.95)
    signal = ndi.gaussian_filter(residual, sigma)
    score = soft + signal * 1.7
    editable = ~fixed & ~conflict
    lateral = ndi.gaussian_filter(disc.astype(float), (1.0, 1.0, 0.0))
    depth = ndi.gaussian_filter(disc.astype(float), (0.0, 0.0, 1.0))
    # Require support in both directions for growth and spare broad faces
    # from erosion. Widen the abstention band as anchor errors grow.
    add = (
        (lateral > 0.14)
        & (depth > 0.12)
        & editable
        & (labels == 0)
        & ndi.binary_dilation(disc)
        & (score > 0.54 + noise * 0.4)
    )
    remove = (
        (lateral < 0.6)
        & editable
        & disc
        & ndi.binary_dilation(labels == 0)
        & (score < 0.34 - noise * 0.55)
    )
    proposal = (disc | add) & ~remove
    notes = {"decision": "abstain", "blur": float(sigma), "noise": float(noise)}
    if not (add | remove).any():
        notes["reason"] = "no supported change"
    elif ndi.label(proposal)[1] != 1:
        notes["reason"] = "connectivity"
    else:
        original[box] = proposal
        notes["decision"] = "revise"
    return original, notes
