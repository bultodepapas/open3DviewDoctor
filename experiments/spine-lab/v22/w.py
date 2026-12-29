"""V22W. Fit two height fields inside a transverse disc outline."""

import numpy as np
from protocol22 import GROUPS, PLANES
from scipy import ndimage as ndi


def _face(samples, valid, cap, step):
    """Estimate a face from single-run sections and adjacent cap contacts."""

    def smooth(field):
        return ndi.gaussian_filter(field.astype(float), (PLANES.step / 2, 1.5))

    # A missing cap yields no contacts. Require a local majority of sampled
    # contacts and at most one cell of disagreement before using a cap.
    weight = smooth(valid)
    estimate = smooth(valid * samples) / np.maximum(weight, 1e-8)
    near = cap.argmax(axis=2) if step > 0 else cap.shape[2] - 1 - cap[..., ::-1].argmax(axis=2)
    touches = valid & cap.any(axis=2) & (near == samples + step)
    support = cap.any(axis=2) & (smooth(touches) > 0.5 * weight)
    boundary = near - step
    use = support & (abs(boundary - estimate) <= 1)
    return np.where(use, 0.6 * boundary + 0.4 * estimate, estimate), int(use.sum())


def refine(obs, key, current):
    """Revise only the boundary of a disc with compatible crossing sections."""
    result = current == key
    notes = {"decision": "abstain"}
    if obs.xfill is None:
        notes["reason"] = "missing crossing sections"
        return result, notes
    bounds = ndi.find_objects(result, max_label=1)[0]
    box = tuple(slice(max(0, s.start - PLANES.step), s.stop + PLANES.step) for s in bounds)
    old = result[box]
    fixed = obs.fixed[box]
    labels = current[box]
    anchor = obs.known[box] == key
    # Use the transverse outline only when it also describes most of the
    # projected profiles on the crossing sections.
    sampled_x = fixed.all(axis=(1, 2))
    sections = anchor & sampled_x[:, None, None]
    rim = (anchor & fixed.all(axis=(0, 1))[None, None, :]).any(axis=2)
    low = sections.argmax(axis=2)
    high = sections.shape[2] - 1 - sections[..., ::-1].argmax(axis=2)
    valid = sections.any(axis=2) & (sections.sum(axis=2) == high - low + 1)
    projected = sections.any(axis=2)
    overlap = (valid & rim).sum() / max(1, (projected | (sampled_x[:, None] & rim)).sum())
    notes["outline_agreement"] = float(overlap)
    if valid.any(axis=1).sum() < 2 or overlap < 0.85:
        notes["reason"] = "insufficient profile agreement"
        return result, notes
    index = 2 * GROUPS[1].index(key)
    lower, upper = GROUPS[2][index : index + 2]
    start, notes["lower_cap_columns"] = _face(low, valid, labels == lower, -1)
    stop, notes["upper_cap_columns"] = _face(high, valid, labels == upper, 1)
    z = np.arange(old.shape[2])
    depth = np.minimum(z - start[..., None], stop[..., None] - z) + 0.5
    target = rim[..., None] & (depth > 0)
    mutable = ~fixed & ((labels == 0) | old) & ndi.binary_dilation(old)
    # Limit extrapolation and leave ambiguous face rounding to the parent.
    nearby = ndi.distance_transform_edt(~valid) <= PLANES.step
    mutable &= nearby[..., None] & (abs(depth) > 0.1)
    mutable &= ~ndi.binary_erosion(old)
    # Use signal only to veto changes. Ignore it near sampled conflicts.
    image = obs.image[box]
    background = image[fixed & (obs.known[box] == 0)]
    if len(background):
        base = np.median(background)
        contrast = np.median(image[anchor]) - base
        noise = np.median(np.abs(background - base))
        if abs(contrast) > 8 * noise:
            value = (image - base) / contrast
            errors = fixed & (anchor | (obs.known[box] == 0)) & (abs(value - anchor) > 0.8)
            reliable = ~ndi.maximum_filter(errors, size=5)
            veto = np.where(target, value < 0.35, value > 0.65)
            mutable &= ~(reliable & veto)
    candidate = np.where(mutable, target, old)
    if np.array_equal(candidate, old):
        notes["reason"] = "no supported change"
    elif ndi.label(candidate)[1] != 1:
        notes["reason"] = "connectivity"
    else:
        result[box] = candidate
        notes["decision"] = "refine"
    return result, notes
