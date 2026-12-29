"""V22Y. Let two libraries of observed boundary patches challenge each disc."""

import numpy as np
from protocol22 import PLANES
from scipy import ndimage as ndi
from scipy.spatial import cKDTree


def _patches(image, xyz, anchor, axial):
    """Describe local contrast and proximity to a sampled axial contour."""
    x, y, z = xyz
    slices = np.flatnonzero(axial & anchor.any(axis=(0, 1)))
    nearest = slices[np.abs(z[:, None] - slices).argmin(axis=1)]
    distance = np.empty(len(z))
    for level in slices:
        plane = anchor[:, :, level]
        margin = ndi.distance_transform_edt(plane) - ndi.distance_transform_edt(~plane)
        use = nearest == level
        distance[use] = margin[x[use], y[use]]

    # Sorting the in-plane neighbours allows different orientations of the
    # same edge to vote together. Retain the order across the two faces.
    smooth = ndi.gaussian_filter(image, 0.7)
    ring = np.sort(
        [np.roll(smooth, shift, axis)[xyz] for axis in (0, 1) for shift in (-1, 1)], axis=0
    )
    signal = np.stack(
        [image[xyz], smooth[xyz], *ring, smooth[x, y, z - 1], smooth[x, y, z + 1]], axis=1
    )
    scale = max(np.ptp(np.percentile(signal[:, 0], [5, 95])), 1e-6)
    return np.column_stack(
        (signal / scale, 0.22 * distance.clip(-3, 3), 0.32 * np.abs(nearest - z))
    )


def _vote(features, labels, train, query):
    distance, index = cKDTree(features[train]).query(features[query], k=7)
    weights = 1 / (distance + 1e-6)
    votes = (weights * labels[train][index]).sum(axis=1) / weights.sum(axis=1)
    return votes, distance.mean(axis=1)


def refine(obs, key, current):
    before = current == key
    if obs.xfill is None:
        return before, {"decision": "missing crossing sections"}
    bounds = ndi.find_objects(before, max_label=1)[0]
    if bounds is None:
        return before, {"decision": "missing disc"}
    box = tuple(slice(max(0, s.start - 4), s.stop + 4) for s in bounds)
    piece = before[box]
    anchor = obs.known[box] == key
    fixed = obs.fixed[box]
    axial = fixed.all(axis=(0, 1))
    image = obs.image[box]
    if not (anchor & axial).any() or not np.isfinite(image).all() or np.ptp(image) == 0:
        return before, {"decision": "insufficient evidence"}

    # Keep edits near the old surface. Include neighbouring object patches
    # as negative examples even though those objects cannot be changed.
    shell = ndi.binary_dilation(piece, iterations=2) & ~ndi.binary_erosion(piece, iterations=2)
    shell[[0, -1]] = False
    shell[:, [0, -1]] = False
    shell[:, :, [0, -1]] = False
    sample = shell & fixed & ~axial
    edit = shell & ~fixed & (piece | (current[box] == 0))
    xyz = np.nonzero(sample | edit)
    labels = anchor[xyz]
    parity = ((xyz[0] + box[0].start - PLANES.start) // PLANES.step) % 2
    banks = [sample[xyz] & (parity == i) for i in (0, 1)]
    if any(min(labels[b].sum(), (~labels[b]).sum()) < 7 for b in banks):
        return before, {"decision": "insufficient crossing patches"}
    features = _patches(image, xyz, anchor, axial)
    target = edit[xyz]
    predictions = []
    errors = []
    for train, check in (banks, banks[::-1]):
        validation, distances = _vote(features, labels, train, check)
        errors.append(float(np.mean((validation >= 0.5) != labels[check])))
        votes, proximity = _vote(features, labels, train, target)
        votes[proximity > 1.5 * np.percentile(distances, 99)] = 0.5
        predictions.append(votes)
    notes = {"validation_errors": errors}
    if max(errors) > 0.15:
        return before, {**notes, "decision": "unreliable patch votes"}

    result = before.copy()
    coords = tuple(axis[target] for axis in xyz)
    add = np.minimum(*predictions) > 0.65
    remove = np.maximum(*predictions) < 0.35
    result[box][coords] = add | (piece[coords] & ~remove)
    components, count = ndi.label(result[box])
    if count > 1:
        # Discard detached additions only. Never prune an original section.
        grounded = np.unique(components[piece & result[box]])
        if len(grounded) == 1:
            result[box] = components == grounded[0]
            count = 1
    if count != 1:
        return before, {**notes, "decision": "disconnected proposal"}
    changed = np.any(result[box] != piece)
    return result, {**notes, "decision": "accepted" if changed else "no consensus"}
