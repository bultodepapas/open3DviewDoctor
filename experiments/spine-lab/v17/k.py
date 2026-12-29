"""V17K lab experiment. Use an orthogonal mask only where it adds stable support."""

import numpy as np
from protocol17 import LABELS, PLANES, fill
from scipy import ndimage as ndi

# Experimental tolerances for this synthetic grid. No registration is fitted here.
MAX_CONFLICT_SHARE = 0.02
PITCH = PLANES.step
CENTRE = PLANES.start


def _closest_shift(primary, cross):
    """Count conflicts on shared lines after six one-cell translations, without wrapping."""
    a = primary[:, PLANES, 1:-1]
    b = cross[PLANES, :, 1:-1]
    costs = []
    for shift in (-1, 1):
        moved = slice(CENTRE + shift, None, PITCH)
        depth = slice(1 + shift, cross.shape[2] - 1 + shift)
        costs.extend(
            (
                np.count_nonzero(a != cross[moved, :, 1:-1]),
                np.count_nonzero(primary[:, moved, 1:-1] != b),
                np.count_nonzero(a != cross[PLANES, :, depth]),
            )
        )
    return int(min(costs))


def _favors_cross(observed, baseline, other, sigma):
    """Estimate which view samples the boundary normal more finely.

    The cross planes resolve X in-plane, the primary planes resolve Y. Use the
    two competing classes' gradients, counting each observed point only once.
    Normalizing by coverage keeps the sampling grid out of the gradients.
    """
    coverage = ndi.gaussian_filter((observed >= 0).astype(np.float32), sigma)
    preference = np.zeros(observed.shape, np.float32)
    for label in (0, *LABELS):
        field = ndi.gaussian_filter((observed == label).astype(np.float32), sigma)
        dx, dy = np.gradient(field / coverage, axis=(0, 1))
        preference += ((baseline == label) | (other == label)) * (abs(dx) - abs(dy))
    return preference > 0


def propose(primary, image, cross, baseline):
    """Keep every primary plane intact. Return a separate dense proposal and audit notes."""
    notes = {"abstained": True, "changed": 0}

    def keep(reason):
        return baseline.copy(), dict(notes, reason=reason)

    if cross is None:
        return keep("missing_cross")
    if cross.shape != primary.swapaxes(0, 1).shape or not np.isin(cross, (0, *LABELS)).all():
        return keep("incompatible_cross")

    a, b = primary[:, PLANES], cross[PLANES]
    conflicts = a != b
    count = int(conflicts.sum())
    support = int(np.count_nonzero(a | b))
    shifted = _closest_shift(primary, cross)
    notes.update(conflicts=count, support=support, best_shift_conflicts=shifted)
    if not support or count > MAX_CONFLICT_SHARE * support:
        return keep("insufficient_agreement")
    # Compare the same depth range for each translation. Ties also fail.
    if shifted <= 2 * np.count_nonzero(conflicts[:, :, 1:-1]):
        return keep("ambiguous_alignment")

    # Protect cells adjoining a conflicting intersection, including a small Z margin.
    veto = np.zeros_like(baseline, dtype=bool)
    veto[PLANES, PLANES] = conflicts
    veto = ndi.maximum_filter(veto, size=(2 * PITCH - 1, 2 * PITCH - 1, PITCH))
    observed = np.full(baseline.shape, -1, dtype=np.int8)
    observed[:, PLANES] = cross
    observed[PLANES] = primary
    other = fill(cross.swapaxes(0, 1).copy()).swapaxes(0, 1)
    stable = _favors_cross(observed, baseline, other, PITCH / 3)
    stable &= _favors_cross(observed, baseline, other, PITCH / 2)

    # Prefer direct observations. In the remaining gaps require both scales.
    # No extrapolation beyond the outer planes of either acquisition.
    use = np.zeros_like(veto)
    use[CENTRE:-CENTRE, CENTRE:-CENTRE] = True
    use[PLANES] = False
    use &= ~veto & (stable | (observed >= 0)) & (baseline != other)
    if not use.any():
        return keep("no_supported_change")
    result = np.where(use, other, baseline)
    for label in (0, *LABELS):
        if ndi.label(result == label)[1] != ndi.label(baseline == label)[1]:
            return keep("component_count_changed")
    notes.update(
        abstained=False,
        changed=int(use.sum()),
        changed_on_cross=int(use[:, PLANES].sum()),
        reason="compatible_planes",
    )
    return result, notes
