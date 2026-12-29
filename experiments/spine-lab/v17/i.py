"""V17I lab proposal for bright synthetic objects. Importing v17i.json never runs this."""

import numpy as np
from protocol17 import fill
from scipy import ndimage as ndi


def _perimeter(mask):
    """Count exposed pixel edges. The frame is fixed, so its contribution cancels."""
    return sum(np.count_nonzero(np.diff(mask, axis=a)) for a in (0, 1))


def _topology(mask):
    # Four-connected foreground with eight-connected background.
    return ndi.label(mask)[1], ndi.label(~mask, structure=np.ones((3, 3)))[1]


def _patches(labels, pixels, key):
    mask = labels == key
    background = labels == 0
    # Calibrate only on this section and instance. Exclude the blurred transition.
    core = pixels[ndi.binary_erosion(mask, iterations=2)]
    ring = pixels[
        ndi.binary_dilation(mask, iterations=6) & ndi.binary_erosion(background, iterations=2)
    ]
    if core.size < 8 or ring.size < 8:
        return
    low, high = np.median(ring), np.median(core)
    noise = max(np.median(abs(core - high)), np.median(abs(ring - low)))
    if high - low <= 6 * noise:
        return
    signal = (pixels - low) / (high - low)
    margin = ndi.binary_dilation(mask, iterations=4) & ndi.binary_dilation(background, iterations=4)
    protected = ndi.binary_dilation(~(background | mask), structure=np.ones((3, 3)), border_value=1)

    for new_value, eligible, support in ((key, background, signal), (0, mask, 1 - signal)):
        # Test whole disagreement regions. Clipping one to the margin could turn
        # a large unrelated bright object into a plausible little addition.
        regions, _ = ndi.label(eligible & (support > 0.5))
        for index, box in enumerate(ndi.find_objects(regions), start=1):
            if max(axis.stop - axis.start for axis in box) > 12:
                continue
            patch = regions == index
            size = np.count_nonzero(patch)
            if not 3 <= size <= 48 or np.any(patch & (~margin | protected)):
                continue
            if np.count_nonzero(support[patch] > 0.72) < 2:
                continue
            candidate = mask ^ patch
            # Filling a notch or trimming a lobe must simplify the boundary.
            # This vetoes growth towards a bright distractor along a flat edge.
            if _perimeter(candidate) >= _perimeter(mask) or _topology(candidate) != _topology(mask):
                continue
            score = np.sum(np.clip(support[patch] - 0.5, 0, 0.5))
            yield score, patch, new_value


def propose(primary, image, cross, baseline):
    """Edit a copy of the sparse mask once, then use the common interpolation."""
    corrected = primary.copy()
    added = removed = slices = 0
    for labels, pixels, target in zip(primary, image, corrected, strict=True):
        if not np.isfinite(pixels).all():
            continue
        options = (p for key in (1, 2, 3) for p in _patches(labels, pixels, key))
        best = max(options, default=None, key=lambda p: p[0])
        if best is None:
            continue
        _, patch, value = best
        target[patch] = value
        slices += 1
        if value:
            added += np.count_nonzero(patch)
        else:
            removed += np.count_nonzero(patch)

    result = fill(corrected) if slices else baseline.copy()
    return result, {
        "abstained": not slices,
        "edited_slices": slices,
        "added_primary": int(added),
        "removed_primary": int(removed),
        "changed_dense": int(np.count_nonzero(result != baseline)),
    }
