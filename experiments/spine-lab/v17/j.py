"""V17J. Test anchored profile interpolation on the lab's synthetic grid only."""

import numpy as np
from scipy import ndimage
from scipy.interpolate import PchipInterpolator


def _profiles(mask):
    """Return inclusive Y endpoints and flag single, untruncated spans at each X,Z."""
    count = mask.sum(axis=1)
    lo = mask.argmax(axis=1)
    hi = mask.shape[1] - 1 - mask[:, ::-1].argmax(axis=1)
    valid = (count == hi - lo + 1) & (lo > 0) & (hi < mask.shape[1] - 1)
    return np.stack((lo, hi), axis=-1), valid


def _candidate(source, base, anchors):
    """Loft the two profile edges independently. Skip missing or split sections."""
    observed, supported = _profiles(source)
    current, simple = _profiles(base)
    proposed = current.copy()
    between = np.zeros(len(base), dtype=bool)
    between[anchors[0] : anchors[-1]] = True
    between[anchors] = False
    eligible = np.zeros_like(simple)
    for z, valid in enumerate(supported.T):
        # Never join runs across a missing or ambiguous anchor.
        boundaries = np.flatnonzero(np.diff(valid, prepend=False, append=False))
        for start, stop in boundaries.reshape(-1, 2):
            if stop - start < 3:
                continue
            knots = anchors[start:stop]
            fit = PchipInterpolator(knots, observed[start:stop, z], extrapolate=False)
            x = np.arange(knots[0] + 1, knots[-1])
            x = x[between[x] & simple[x, z]]
            edges = np.rint(fit(x)).astype(int)
            # Require overlap with the parent profile and limit either edge to one cell.
            old = current[x, z]
            overlap = np.maximum(old[:, 0], edges[:, 0]) <= np.minimum(old[:, 1], edges[:, 1])
            proposed[x[overlap], z] += np.clip((edges - old)[overlap], -1, 1)
            eligible[x[overlap], z] = True

    y = np.arange(base.shape[1])[None, :, None]
    inside = (y >= proposed[:, None, :, 0]) & (y <= proposed[:, None, :, 1])
    skipped = between[:, None] & base.any(axis=1) & ~eligible
    return np.where(eligible[:, None, :], inside, base), int(skipped.sum())


def propose(primary, image, cross, baseline):
    """Propose a reversible copy from primary labels alone. No image or cross-series input."""
    anchors = np.arange(2, len(baseline), 5)
    if not np.array_equal(primary, baseline[anchors]):
        raise ValueError("V17J requires an unchanged primary grid at x=2::5")

    output = baseline.copy()
    candidates = {}
    skipped = 0
    for label in (1, 2, 3):
        mask, count = _candidate(primary == label, baseline == label, anchors)
        candidates[label] = mask
        skipped += count

    # Veto edits next to another label in either version, including simultaneous
    # claims on empty cells. Decide symmetrically before writing any label.
    protected = 0
    reverted = []
    for label, candidate in candidates.items():
        parent = baseline == label
        others = (baseline != 0) & ~parent
        for key, mask in candidates.items():
            if key != label:
                others |= mask
        changed = parent ^ candidate
        blocked = changed & ndimage.binary_dilation(others)
        protected += int(blocked.sum())
        candidate = np.where(blocked, parent, candidate)
        if ndimage.label(candidate)[1] != ndimage.label(parent)[1]:
            reverted.append(label)
            continue
        output[parent & ~candidate] = 0
        output[candidate & ~parent] = label

    return output, {
        "changed_voxels": int((output != baseline).sum()),
        "abstained_profiles": skipped,
        "protected_edits": protected,
        "reverted_labels": reverted,
    }
