"""V21T. Lock one object at a time, working through successive interfaces."""

import numpy as np
from protocol21 import GROUPS, PLANES
from scipy import ndimage as ndi

BONES, DISCS, CAPS, NERVES, TENDONS, MUSCLES, ORGANS = GROUPS


def _order():
    yield BONES[0]
    for i, disc in enumerate(DISCS):
        yield CAPS[2 * i]
        yield disc
        yield CAPS[2 * i + 1]
        yield BONES[i + 1]
    yield from NERVES
    yield from TENDONS
    yield from MUSCLES
    yield from ORGANS


def _profiles(anchor, origin):
    """Interpolate both edges of single runs between adjacent sampled planes.

    The leading dimension indexes sections, the last spans a profile. Keep
    the ordinary shape fill where an edge is missing or a row has a gap.
    """
    start = (PLANES.start - origin) % PLANES.step
    sections = anchor[start :: PLANES.step]
    length = sections.shape[-1]
    lo = sections.argmax(axis=-1)
    hi = length - 1 - sections[..., ::-1].argmax(axis=-1)
    valid = sections.sum(axis=-1) == hi - lo + 1
    pairs = valid[:-1] & valid[1:]
    score = np.zeros(anchor.shape, np.float32)
    locations = np.arange(length, dtype=np.float32)
    for offset in range(1, PLANES.step):
        t = offset / PLANES.step
        left = (1 - t) * lo[:-1] + t * lo[1:]
        right = (1 - t) * hi[:-1] + t * hi[1:]
        margin = np.minimum(locations - left[..., None], right[..., None] - locations)
        target = score[start + offset :: PLANES.step][: len(pairs)]
        target[:] = pairs[..., None] * np.clip(margin + 0.5, -1, 1)
    return score, int(pairs.sum()), int(sections.any(axis=(1, 2)).sum())


def _fit(obs, key, box, locked):
    anchor = obs.known[box] == key
    fixed = obs.fixed[box]
    axial = obs.zfill[box]
    cross = obs.xfill[box] if obs.xfill is not None else None
    # Preserve short stacked sections by fitting the two Z edges in each
    # crossing view. For long paths, follow X edges through the primary stack.
    use_cross = cross is not None and key in BONES + CAPS + DISCS
    if use_cross:
        profile, pairs, sections = _profiles(anchor, box[0].start)
        main, other = cross, axial
    else:
        profile, pairs, sections = _profiles(anchor.T, box[2].start)
        profile = profile.T
        main, other = axial, cross
    if other is None:
        other = main
    preference = 0.85 if key in CAPS + DISCS + NERVES[:2] else 0.65
    shape = preference * (main == key).astype(np.float32) + (1 - preference) * (other == key)
    shape[fixed] = anchor[fixed]
    support = ndi.binary_dilation((shape > 0) | (profile > 0))
    score = 0.5 * shape + 0.5 * ndi.gaussian_filter(shape, 0.75) + 0.22 * profile

    # Compare the exposed wall to nearby observed background. Withhold image
    # guidance at interfaces and where sampled labels contradict the signal.
    image = obs.image[box]
    exposed = ndi.binary_erosion(((main == key) | (main == 0)) & ((other == key) | (other == 0)))
    background = image[fixed & (obs.known[box] == 0) & ~support]
    guided = 0
    if len(background) and anchor.any():
        base = np.median(background)
        delta = np.median(image[anchor]) - base
        noise = np.median(np.abs(background - base))
        if abs(delta) > 6 * noise:
            value = np.clip((image - base) / delta, 0, 1)
            conflict = fixed & support & exposed & (np.abs(value - anchor) > 0.8)
            blocked = ndi.maximum_filter(conflict, size=7)
            shell = support & ~fixed & exposed & ~blocked & ~locked
            score[shell] = 0.28 * score[shell] + 0.72 * value[shell]
            guided = int(shell.sum())

    candidate = (score >= 0.48) & support & ~fixed
    connected, count = ndi.label((candidate & ~locked) | anchor)
    grounded = np.zeros(count + 1, dtype=bool)
    grounded[connected[anchor]] = True
    return grounded[connected], {
        "axis": "x" if use_cross else "z",
        "sections": sections,
        "components": int(grounded.sum()),
        "review_gap": bool(grounded.sum() > 1),
        "paired_profiles": pairs,
        "image_guided": guided,
        "locked_conflicts": int((candidate & locked).sum()),
        "discarded_components": count - int(grounded.sum()),
    }


def steps(obs):
    """Emit a fresh mask after fitting and locking just the current piece."""
    locked = np.zeros(obs.known.shape, bool)
    boxes = ndi.find_objects(obs.known, max_label=max(ORGANS))
    for key in _order():
        bounds = boxes[key - 1]
        if key not in obs.keys:
            continue
        if bounds is None:
            raise ValueError(f"Expected observation for key {key}")
        box = tuple(slice(max(0, s.start - 6), s.stop + 6) for s in bounds)
        piece, notes = _fit(obs, key, box, locked[box])
        locked[box] |= piece
        mask = np.zeros_like(locked)
        mask[box] = piece
        mask.flags.writeable = False
        yield key, mask, notes
