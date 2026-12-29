"""V21V. Order by evidence, then contest one object's boundary at a time."""

import numpy as np
from protocol21 import GROUPS
from scipy import ndimage as ndi

# Prefer the plane resolving the thin dimension. Short branches need both views.
BONES, DISCS, CAPS, NERVES, TENDONS, MUSCLES, ORGANS = GROUPS
PRIMARY = {
    key: weight
    for group, weight in zip(GROUPS, (0.42, 0.10, 0.05, 0.92, 0.86, 0.76, 0.48), strict=True)
    for key in group
}
PRIMARY.update(dict.fromkeys(NERVES[2:], 0.82))


def _schedule(obs):
    """Only the earliest remaining supported disc is eligible at each turn."""
    boxes = ndi.find_objects(obs.known)
    pending = {}
    for key in obs.keys:
        box = tuple(slice(max(0, s.start - 5), s.stop + 5) for s in boxes[key - 1])
        count = int(np.count_nonzero(obs.known[box] == key))
        confidence = count / (count + 150)
        if obs.xfill is not None:
            a, b = obs.zfill[box] == key, obs.xfill[box] == key
            overlap = np.count_nonzero(a & b) / max(1, np.count_nonzero(a | b))
            confidence *= 0.5 + 0.5 * overlap
        pending[key] = (confidence, box)
    while pending:
        first = next((k for k in DISCS if k in pending), None)
        eligible = (k for k in pending if k not in DISCS or k == first)
        key = max(eligible, key=lambda k: (pending[k][0], -k))
        confidence, box = pending.pop(key)
        yield key, confidence, box


def _levels(obs):
    """Estimate synthetic signal levels and background noise from samples only."""
    sample = obs.image[obs.fixed]
    labels = obs.known[obs.fixed]
    levels = np.zeros(256, np.float32)
    for label in (0, *obs.keys):
        pixels = sample[labels == label]
        # Narrow tubes have few interior samples. Edge blur biases their median.
        levels[label] = (
            np.percentile(pixels, 90) if label in NERVES + TENDONS else np.median(pixels)
        )
    noise = 1.4826 * np.median(np.abs(sample[labels == 0] - levels[0]))
    return levels, max(float(noise), 1e-5)


def _blur(a):
    return ndi.gaussian_filter(a, 0.78, radius=2)


def _build(obs, key, box, locked, levels, noise):
    z = obs.zfill[box]
    x = z if obs.xfill is None else obs.xfill[box]
    fixed, known, image = obs.fixed[box], obs.known[box], obs.image[box]
    anchors = known == key
    w = PRIMARY[key] if obs.xfill is not None else 1.0

    def votes(label):
        field = w * (z == label).astype(np.float32) + (1 - w) * (x == label)
        field[fixed] = known[fixed] == label
        return _blur(field)

    own = votes(key)
    support = ndi.binary_dilation((z == key) | (x == key) | anchors)
    band = support & ~fixed & ~locked
    # On each boundary compare against the strongest *individual* local rival,
    # including background. A junction should not pool unrelated competitors.
    rival = np.zeros_like(own)
    partner = np.zeros_like(z)
    nearby = ndi.binary_dilation(support, iterations=2)
    for label in np.unique(np.concatenate((x[nearby], z[nearby], known[nearby]))):
        if label == key:
            continue
        weight = votes(label)
        stronger = weight > rival
        partner[stronger] = label
        rival[stronger] = weight[stronger]

    # Discount signal wherever nearby sampled outlines disagree with the image.
    expected = w * levels[z] + (1 - w) * levels[x]
    expected[fixed] = levels[known[fixed]]
    conflict = fixed & (abs(image - _blur(expected)) > 3 * noise)
    blocked = ndi.uniform_filter(conflict.astype(np.float32), size=7) > 0.018
    difference = levels[key] - levels[partner]
    reliable = band & ~blocked & (abs(difference) > 4 * noise)
    # Compare observed contrast with the midpoint of the two levels. Cap its
    # influence at shared interfaces where a third neighbour can bias the signal.
    score = own - rival
    signal = (image[reliable] - levels[partner[reliable]]) / difference[reliable]
    vote = np.clip(3.5 * (signal - 0.5), -1, 1)
    blend = np.where(partner[reliable] == 0, 0.73, 0.38)
    score[reliable] += blend * (vote - score[reliable])

    notes = {"primary_weight": w, "contrast_cells": int(reliable.sum())}
    if key in DISCS:
        # Check each face separately. Never extend through a sampled paired cap.
        i = DISCS.index(key)
        notes["disc"] = i + 1
        faces = {}
        for name, cap, stride in zip(
            ("low", "high"), CAPS[2 * i : 2 * i + 2], (-1, 1), strict=True
        ):
            if cap not in obs.keys:
                faces[name] = None
                continue
            face = ((known == cap) | ((x == cap) & ~fixed & (obs.xfill is not None)))[
                :, :, ::stride
            ]
            beyond = np.logical_or.accumulate(face, axis=2)[:, :, ::stride]
            faces[name] = {"cap": cap, "excluded": int((band & beyond).sum())}
            band &= ~beyond
        notes["interfaces"] = faces

    # Reject a section unsupported by either interpolant unless contrast and
    # adjacent sections both support the proposed extension.
    candidate = band & (score > 0.025)
    direct = ((x == key) | (z == key) | anchors).any(axis=(0, 1))
    candidate &= direct | (reliable & ndi.maximum_filter1d(direct, 3))
    ids, n = ndi.label(candidate | anchors)
    grounded = np.zeros(n + 1, bool)
    grounded[ids[anchors]] = True
    piece = grounded[ids]
    notes["sections"] = [
        {"z": box[2].start + j, "fixed": int(a), "accepted": int(b), "held": int(c)}
        for j, (a, b, c) in enumerate(
            zip(anchors.sum((0, 1)), piece.sum((0, 1)), (band & ~piece).sum((0, 1)), strict=True)
        )
        if b or c
    ]
    return piece, notes


def steps(obs):
    levels, noise = _levels(obs)
    locked = np.zeros_like(obs.fixed)
    for key, confidence, box in _schedule(obs):
        part, notes = _build(obs, key, box, locked[box], levels, noise)
        mask = np.zeros_like(locked)
        mask[box] = part
        locked[box] |= part
        mask.flags.writeable = False
        yield int(key), mask, {"support_score": confidence, **notes}
