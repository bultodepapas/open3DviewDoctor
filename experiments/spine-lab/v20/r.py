"""V20R. Let two independent reconstructions compete only where they differ."""

import numpy as np
from protocol20 import PLANES, fill_cross
from scipy.ndimage import gaussian_filter, uniform_filter


def _misses(prediction, observed, axis):
    """Check against the OTHER acquisition before copying its sections into the result."""
    key = [slice(None)] * 3
    key[axis] = PLANES
    errors = np.zeros(prediction.shape, dtype=np.float32)
    errors[tuple(key)] = prediction[tuple(key)] != observed
    count = int(errors.sum())
    # A one-voxel error on a nearby section matters more than a remote error.
    density = gaussian_filter(errors, 1.6, mode="constant")
    return count, density


def _agreement(primary, other, indices):
    """Count face neighbours that independently support either candidate."""
    a, b = primary[indices], other[indices]
    votes = np.zeros(a.size, dtype=np.int8)
    for axis, line in enumerate(indices):
        for step in (-1, 1):
            valid = (line + step >= 0) & (line + step < primary.shape[axis])
            neighbour = list(indices)
            neighbour[axis] = np.clip(line + step, 0, primary.shape[axis] - 1)
            p, q = primary[tuple(neighbour)], other[tuple(neighbour)]
            shared = valid & (p == q)
            votes += shared & (p == b)
            votes -= shared & (p == a)
    return votes


def _contrast(image, locked, result, indices, a, b):
    """Robust two-way intensity vote. Abstain for weak separation and outliers."""
    vote = np.zeros(a.size, dtype=np.float32)
    if image is None:
        return vote, 0
    values, labels = image[locked], result[locked]
    centre = np.full(256, np.nan)
    spread = np.full(256, np.inf)
    for label in np.unique(labels):
        samples = values[(labels == label) & np.isfinite(values)]
        if samples.size >= 24:
            centre[label] = np.median(samples)
            spread[label] = 1.4826 * np.median(np.abs(samples - centre[label]))
    gap = np.abs(centre[a] - centre[b])
    noise = np.maximum(spread[a], spread[b])
    pixels = image[indices]
    da, db = np.abs(pixels - centre[a]), np.abs(pixels - centre[b])
    usable = np.isfinite(pixels) & (gap > 2 * noise) & (np.minimum(da, db) <= 3 * noise + 0.3 * gap)
    vote[usable] = (da[usable] - db[usable]) / gap[usable]
    # A displaced image can give confident votes against known sections.
    # Discount the entire local neighbourhood when many locked samples disagree.
    estimate = np.zeros(result.shape, dtype=np.float32)
    estimate[locked] = np.nan_to_num(centre[labels])
    predicted = (
        gaussian_filter(estimate, 0.8)[locked]
        / gaussian_filter(locked.astype(np.float32), 0.8)[locked]
    )
    residual = np.abs(values - predicted)
    outliers = np.zeros(result.shape, dtype=np.float32)
    outliers[locked] = residual > 3 * spread[labels]
    fraction = uniform_filter(outliers, size=9, mode="constant")[indices] / locked.mean()
    gain = np.clip(2 - 10 * fraction, 0, 1)
    reduced = int(np.count_nonzero((gain < 1) & (vote != 0)))
    return vote * gain, reduced


def propose(primary, cross, image, baseline):
    """Resolve only unobserved disagreements. Positive scores favour the cross view."""
    result = baseline.copy()
    result[:, :, PLANES] = primary
    if cross is None:
        return result, {"rivals": {"decision": "primary only"}}

    other = fill_cross(cross)
    primary_errors, p = _misses(baseline, cross, axis=0)
    cross_errors, q = _misses(other, primary, axis=2)
    result[PLANES] = cross
    locked = np.zeros(result.shape, dtype=bool)
    locked[:, :, PLANES] = locked[PLANES] = True
    indices = np.nonzero((baseline != other) & ~locked)
    a, b = baseline[indices], other[indices]
    x, _, z = indices
    planes = np.arange(result.shape[0])[PLANES]
    distance = np.abs(np.arange(result.shape[0])[:, None] - planes).min(axis=1)

    # A nearby miss costs up to two votes. A small floor damps isolated misses.
    accuracy = (p[indices] - q[indices]) / (p[indices] + q[indices] + 0.025)
    proximity = distance[z] - distance[x]
    neighbours = _agreement(baseline, other, indices)
    contrast, reduced = _contrast(image, locked, result, indices, a, b)
    geometry = 2 * accuracy + 0.5 * proximity + 0.25 * neighbours
    score = geometry + 4 * contrast
    keep_cross = score > 0
    result[indices] = np.where(keep_cross, b, a)
    return result, {
        "rivals": {
            "primary_misses": primary_errors,
            "cross_misses": cross_errors,
            "disputed": int(a.size),
        },
        "geometry": {"cross_votes": int((geometry > 0).sum())},
        "contrast": {
            "discounted": reduced,
            "votes": int(np.count_nonzero(contrast)),
            "reversals": int(np.count_nonzero((geometry > 0) != keep_cross)),
        },
        "selection": {
            "cross": int(keep_cross.sum()),
            "primary": int((~keep_cross).sum()),
            "close_calls": int((np.abs(score) < 0.25).sum()),
        },
    }
