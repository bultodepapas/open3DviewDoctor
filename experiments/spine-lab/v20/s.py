"""Simultaneous local competition on a synthetic grid. No anatomical priority."""

import numpy as np
from protocol20 import PLANES, fill_cross
from scipy import ndimage as ndi


def _appearance(image, locked, initial, labels, band, votes):
    """Shared robust noise scale keeps broad classes from winning by default."""
    samples, observed = image[locked], initial[locked]
    centers, spreads = [], []
    for label in labels:
        region = samples[observed == label]
        center = np.median(region)
        centers.append(center)
        spreads.append(1.4826 * np.median(np.abs(region - center)))
    noise = max(float(np.median(spreads)), float(np.ptp(centers)) * 0.02)
    if noise == 0 or np.ptp(centers) < 1.5 * noise:
        return None, 0
    # Clip the loss so an outlier cannot overrule strong spatial agreement.
    levels = np.asarray(centers)[:, None]
    local = np.sum(votes * levels, axis=0) / votes.sum(axis=0)
    residual = (image[band] - 0.52 * levels - 0.48 * local) / noise
    # Compare the blurred baseline to independent samples on fixed sections.
    # Many nearby mismatches suggest poor local alignment.
    expected = ndi.gaussian_filter(np.asarray(centers)[np.searchsorted(labels, initial)], 0.8)
    mismatch = locked & (np.abs(expected - image) > 3 * noise)
    conflict = ndi.uniform_filter(mismatch.astype(np.float32), 7)[band]
    weight = np.clip(1 - conflict / (0.18 * locked.mean()), 0, 1)
    return weight * np.minimum(0.5 * residual**2, 5.0), int(np.count_nonzero(weight < 0.5))


def _votes(field, labels, band):
    """Only consider candidates with local support. Outside the grid has no votes."""
    return np.stack(
        [
            ndi.gaussian_filter(
                (field == label).astype(np.float32), 0.80, radius=2, mode="constant"
            )[band]
            for label in labels
        ]
    )


def _compete(scores, labels, original):
    # Near ties keep the original assignment, independent of numeric label order.
    best = np.argmax(scores, axis=0)
    top = np.partition(scores, -2, axis=0)[-2:]
    tied = top[1] - top[0] < 0.12
    return np.where(tied, original, labels[best]), int(tied.sum())


def propose(primary, cross, image, baseline):
    """Score nearby candidates together, then update once from a frozen snapshot."""
    locked = np.zeros_like(baseline, dtype=bool)
    locked[:, :, PLANES] = True
    initial = baseline.copy()
    initial[:, :, PLANES] = primary
    other = None
    if cross is not None:
        locked[PLANES] = True
        initial[PLANES] = cross
        other = fill_cross(cross)
    observed = initial[locked]
    labels = np.unique(observed)
    boundary = ndi.maximum_filter(initial, 5) != ndi.minimum_filter(initial, 5)
    if other is not None:
        boundary |= initial != other
    band = np.nonzero(boundary & ~locked)
    notes = {
        "anchors": {"cross": cross is not None, "labels": labels.tolist()},
        "competition": {"candidates": len(band[0])},
    }
    if not len(band[0]) or len(labels) < 2:
        notes["competition"]["decision"] = "no contested space"
        return initial, notes

    votes = _votes(initial, labels, band)
    if other is not None:
        votes = 0.60 * votes + 0.40 * _votes(other, labels, band)
    scores = np.log(np.maximum(votes, 1e-8))
    loss, discounted = _appearance(image, locked, initial, labels, band, votes)
    if loss is not None:
        scores -= 0.70 * loss
    original = initial[band]
    first, ties = _compete(scores, labels, original)
    notes["competition"].update(
        contrast=loss is not None,
        discounted=discounted,
        ties=ties,
        changes=int(np.count_nonzero(first != original)),
    )

    snapshot = initial.copy()
    snapshot[band] = first
    # One shared neighbourhood update suppresses isolated winners without
    # allowing any previous winner to expand the original set of candidates.
    scores += 2.0 * _votes(snapshot, labels, band)
    final, ties = _compete(scores, labels, original)
    initial[band] = final
    notes["consensus"] = {
        "ties": ties,
        "revisions": int(np.count_nonzero(final != first)),
        "changes": int(np.count_nonzero(final != original)),
    }
    # Reconsider isolated voxels only. A strict face-neighbour majority is
    # required, and all decisions read from the same pre-repair snapshot.
    points = np.column_stack(band)
    offsets = np.vstack([np.eye(3, dtype=int), -np.eye(3, dtype=int)])
    adjacent = points[:, None, :] + offsets + 1
    neighbours = np.pad(initial, 1, constant_values=255)[tuple(adjacent.transpose(2, 0, 1))]
    isolated = ~np.any(neighbours == final[:, None], axis=1)
    counts = (neighbours[isolated, :, None] == labels).sum(axis=1)
    majority = counts.max(axis=1) >= 4
    # If neighbours split evenly, favour the original when it shares the lead.
    revert = ((labels == original[isolated, None]) & (counts == 3)).any(axis=1)
    final[np.flatnonzero(isolated)[revert]] = original[isolated][revert]
    final[np.flatnonzero(isolated)[majority]] = labels[counts[majority].argmax(axis=1)]
    initial[band] = final
    notes["cleanup"] = {
        "isolated": int(isolated.sum()),
        "reassigned": int((majority | revert).sum()),
    }
    return initial, notes
