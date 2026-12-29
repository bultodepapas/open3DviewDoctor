"""Describe solid occupancy against two fixed predictions on a shared acquired grid.

The predictions can share errors. Agreement describes these arrays only and cannot
approve an edit or establish that a structure is present or missing.
"""

import numpy as np
from scipy import ndimage as ndi

_NEIGHBOURS = ndi.generate_binary_structure(3, 2)  # 18-connected, as in GOLD 06


def _count(mask):
    return int(np.count_nonzero(mask))


def _dice(x, y):
    n = _count(x) + _count(y)
    return 2 * _count(x & y) / n if n else None


def _components(active):
    """Label a tight crop. Report an actual grid point in each of the ten largest groups."""
    if not active.any():
        return {"count": 0, "largest": 0, "top": []}
    (box,) = ndi.find_objects(active, max_label=1)
    crop = active[box]
    labels, count = ndi.label(crop, structure=_NEIGHBOURS)
    # Keep only foreground indices when counting and locating components.
    flat = np.flatnonzero(crop)
    ids = labels.ravel()[flat]
    sizes = np.bincount(ids)[1:]
    first = np.full(count + 1, crop.size, dtype=np.intp)
    np.minimum.at(first, ids, flat)
    origin = np.array([s.start for s in box])
    top = []
    for i in np.argsort(-sizes, kind="stable")[:10]:
        index = origin + np.unravel_index(first[i + 1], crop.shape)
        top.append({"samples": int(sizes[i]), "index": index.tolist()})
    return {"count": int(count), "largest": top[0]["samples"], "top": top}


def compare(before, after, a, b, visible) -> dict:
    """Compare two rasterized solids against reconciled boolean masks a and b.

    All five 3D arrays must already share a frame. The caller must exclude slice
    gaps and sites outside either acquisition from visible. Counts and Dice use
    only visible sites.
    Dice is undefined (None) for two empty sets. Prediction disagreements enter
    individual Dice scores but supply no consensus gain, loss or error.

    A positive gain fills an omitted site, a negative gain removes occupancy
    outside both predictions. Losses reverse these changes. New omissions are
    grouped separately, even when they extend an existing omission. Component
    counts include singletons. Indices are zero-based in input array order.
    """
    grids = (before, after, a, b, visible)
    for grid in grids:
        if not isinstance(grid, np.ndarray) or grid.dtype != bool or np.ma.isMaskedArray(grid):
            raise TypeError("Expected boolean arrays with coverage specified by visible")
        if grid.ndim != 3 or not grid.size or grid.shape != before.shape:
            raise ValueError("Expected nonempty 3D grids of identical shape")

    before, after, a, b = (grid & visible for grid in grids[:4])
    positive = a & b
    negative = visible & ~(a | b)

    def snapshot(solid):
        omitted = positive & ~solid
        missing = _count(omitted)
        extra = _count(negative & solid)
        return {
            "occupied": _count(solid),
            "omitted": missing,
            "outside_both": extra,
            "errors": missing + extra,
            "dice_a": _dice(solid, a),
            "dice_b": _dice(solid, b),
            "omission_components": _components(omitted),
        }

    added = after & ~before
    removed = before & ~after
    new_omissions = positive & removed
    filled = _count(positive & added)
    lost = _count(new_omissions)
    trimmed = _count(negative & removed)
    extended = _count(negative & added)
    return {
        "visible": _count(visible),
        "changed": _count(added) + _count(removed),
        "both_positive": _count(positive),
        "both_negative": _count(negative),
        "disagree": _count(a ^ b),
        "changed_disagree": _count((a ^ b) & (before ^ after)),
        "positive_gains": filled,
        "positive_losses": lost,
        "negative_gains": trimmed,
        "negative_losses": extended,
        "gains": filled + trimmed,
        "losses": lost + extended,
        "dice_ab": _dice(a, b),
        "before": snapshot(before),
        "after": snapshot(after),
        "new_omission_components": _components(new_omissions),
    }
