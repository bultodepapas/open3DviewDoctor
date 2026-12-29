"""V21U. Reserve thin paths first, then sheets, then individual solids."""

from itertools import pairwise

import numpy as np
from protocol21 import GROUPS, PLANES
from scipy import ndimage as ndi

BONES, DISCS, SHEETS, NERVES, TENDONS, MUSCLES, ORGANS = GROUPS


def _profile(section):
    points = np.argwhere(section)
    if not len(points) or ndi.label(section, np.ones((3, 3)))[1] != 1:
        return None
    centre = points.mean(axis=0)
    if not section[tuple(np.rint(centre).astype(int))]:
        return None
    # Equivalent radius, with elongation estimated from the observed footprint.
    variance = points.var(axis=0) + 1 / 12
    ratio = np.clip((variance[0] / variance[1]) ** 0.25, 0.65, 1.55)
    return centre, np.sqrt(len(points) / np.pi) * np.array([ratio, 1 / ratio])


def _trace(anchors, forbidden, axis, offset, notes):
    """Interpolate elliptical sections only inside short, corroborated spans."""
    sections, stop = (np.moveaxis(a, axis, 0) for a in (anchors, forbidden))
    out = sections.copy()
    grid = np.indices(sections.shape[1:])
    planes = range((PLANES.start - offset) % PLANES.step, len(out), PLANES.step)
    profiles = {i: _profile(sections[i]) for i in planes}
    spans = []
    notes.update(axis="xyz"[axis], spans=spans)
    for a, b in pairwise(planes):
        if not (sections[a].any() or sections[b].any()):
            continue
        decision = {"start": a + offset, "end": b + offset, "decision": "missing or split"}
        spans.append(decision)
        if profiles[a] is None or profiles[b] is None:
            continue
        ca, ra = profiles[a]
        cb, rb = profiles[b]
        if np.linalg.norm(cb - ca) > 1.6 * (b - a) or np.max(abs(np.log(rb / ra))) > 1:
            decision["decision"] = "abrupt change"
            continue
        slab = out[a : b + 1].copy()
        for i in range(a + 1, b):
            t = (i - a) / (b - a)
            c = ca + t * (cb - ca)
            r = ra + t * (rb - ra)
            distance = np.sum(((grid - c[:, None, None]) / r[:, None, None]) ** 2, axis=0)
            # A section with contradictory central samples vetoes the span.
            if np.any(stop[i] & (distance < 0.24)):
                decision["decision"] = "blocked centre"
                break
            slab[i - a] |= (distance <= 1.04) & ~stop[i]
        else:
            if ndi.label(slab)[1] != 1:
                decision["decision"] = "disconnected"
                continue
            out[a : b + 1] = slab
            decision["decision"] = "traced"
    return np.moveaxis(out, 0, axis)


def _sheet(anchors, primary, cross, notes):
    """Fit the midline and thickness of a sheet along each cross-view row."""
    if cross is None or not cross.any():
        notes["fit"] = "primary footprint only"
        return anchors.copy()
    notes["fit"] = "row centres and widths"
    z = np.arange(anchors.shape[2])
    width = cross.sum(axis=2)
    weight = ndi.gaussian_filter(width.astype(float), (1.8, 0.8))
    moment = ndi.gaussian_filter(cross @ z.astype(float), (1.8, 0.8))
    centre = moment / np.maximum(weight, 1e-6)
    radius = 0.5 * np.maximum(weight, 1)
    near = np.abs(z - centre[..., None]) <= radius[..., None]
    return (near & (weight[..., None] > 0.45)) | (cross & (primary | near))


def _solid(primary, cross, anchors, background, competing, image, disc, notes):
    coarse = primary.astype(np.float32)
    if cross is not None:
        w = 0.9 if disc else 0.5
        coarse = (1 - w) * coarse + w * cross
    prior = ndi.gaussian_filter(coarse, 0.85)
    score = 0.4 * coarse + 0.6 * prior
    # Use contrast only on exposed walls and only if native contours agree.
    core = image[anchors & (prior > 0.7)]
    outside = image[background & (prior < 0.02)]
    notes["fit"] = "contours"
    if len(core) >= 8 and len(outside) >= 8:
        low, high = np.median(outside), np.median(core)
        noise = np.median(abs(outside - low))
        if abs(high - low) > 6 * noise:
            signal = np.clip((image - low) / (high - low), 0, 1)
            conflicts = (anchors & (signal < 0.25)) | (background & (signal > 0.75))
            safe = ~ndi.maximum_filter(conflicts, size=7) & ~ndi.binary_dilation(competing)
            shell = safe & (prior > 0.02) & (prior < 0.98)
            score[shell] = 0.25 * prior[shell] + 0.75 * signal[shell]
            notes.update(fit="contours and signal", checked=int(shell.sum()))
    return score >= 0.49


def _planes(coords):
    return np.unique(coords[coords % PLANES.step == PLANES.start]).tolist()


def steps(obs):
    locked = np.zeros_like(obs.fixed)
    bounds = ndi.find_objects(obs.known)
    for key in NERVES + TENDONS + SHEETS + DISCS + BONES + MUSCLES + ORGANS:
        if key not in obs.keys:
            continue
        box = tuple(slice(max(0, s.start - 5), s.stop + 5) for s in bounds[key - 1])
        anchors = obs.known[box] == key
        forbidden = (obs.fixed[box] & ~anchors) | locked[box]
        primary = obs.zfill[box] == key
        cross = None if obs.xfill is None else obs.xfill[box] == key
        points = [a + s.start for a, s in zip(np.where(anchors), box, strict=True)]
        notes = {"z_sections": _planes(points[2])}
        if cross is not None:
            notes["x_sections"] = _planes(points[0])
        if key in NERVES + TENDONS:
            axis = 0 if cross is not None and np.ptp(points[0]) > np.ptp(points[2]) else 2
            raw = _trace(anchors, forbidden, axis, box[axis].start, notes)
        elif key in SHEETS:
            raw = _sheet(anchors, primary, cross, notes)
        else:
            background = obs.fixed[box] & (obs.known[box] == 0)
            competing = (obs.zfill[box] != 0) & ~primary
            if cross is not None:
                competing |= (obs.xfill[box] != 0) & ~cross
            raw = _solid(
                primary, cross, anchors, background, competing, obs.image[box], key in DISCS, notes
            )
        components, count = ndi.label(anchors | (raw & ~forbidden))
        keep = np.zeros(count + 1, dtype=bool)
        keep[components[anchors]] = True
        piece = np.zeros_like(locked)
        piece[box] = keep[components]
        locked[box] |= piece[box]
        notes.update(components=int(keep.sum()), discarded=int(count - keep.sum()))
        yield key, piece, notes
