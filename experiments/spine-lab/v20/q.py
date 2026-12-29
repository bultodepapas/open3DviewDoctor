"""V20Q. Transport small contours along short, uniquely supported centre lines."""

import itertools

import numpy as np
from protocol20 import PLANES, fill_cross
from scipy import ndimage as ndi


def _section(mask):
    """Decline ambiguous branches, even if one component is much larger."""
    points = np.argwhere(mask)
    if not len(points) or ndi.label(mask, structure=np.ones((3, 3)))[1] != 1:
        return None
    centre = points.mean(axis=0)
    if not mask[tuple(np.rint(centre).astype(int))]:
        return None
    return centre, points


def _trace(stack, out, fixed, label, log):
    # Work with the sparse axis last, including for the complementary stack.
    planes = np.arange(out.shape[2])[PLANES]
    sections = [_section(mask == label) for mask in stack.transpose(2, 0, 1)]
    for i, (a, b) in enumerate(itertools.pairwise(sections)):
        if a is None or b is None:
            log["skipped"] += 1
            continue
        ca, pa = a
        cb, pb = b
        delta = cb - ca
        gap = planes[i + 1] - planes[i]
        if np.linalg.norm(delta) > 1.5 * gap or max(len(pa), len(pb)) > 3 * min(len(pa), len(pb)):
            log["rejected"] += 1
            continue
        lo = np.maximum(np.minimum(pa.min(0), pb.min(0)) - 2, 0)
        hi = np.maximum(pa.max(0), pb.max(0)) + 3
        box = (slice(lo[0], hi[0]), slice(lo[1], hi[1]), slice(planes[i] + 1, planes[i + 1]))
        region = out[box]
        grid = np.indices(region.shape, dtype=float)[:2] + lo[:, None, None, None]
        t = np.arange(1, gap) / gap

        # Align both footprints to the proposed centre before blending their edges.
        def sample(index, offset, grid=grid, delta=delta):
            mask = (stack[:, :, index] == label).astype(np.float32)
            return ndi.map_coordinates(mask, grid - delta[:, None, None, None] * offset, order=1)

        score = (1 - t) * sample(i, t) + t * sample(i + 1, t - 1)
        if np.any(fixed[box] & (region != label) & (score >= 0.95)):
            log["rejected"] += 1
            continue
        candidate = (score >= 0.5) & ((~fixed[box] & (region == 0)) | (region == label))
        ends = stack[box[:2] + (slice(i, i + 2),)] == label
        segment = np.concatenate([ends[..., :1], candidate, ends[..., 1:]], axis=2)
        if ndi.label(segment)[1] != 1:
            log["rejected"] += 1
            continue
        region[candidate & (region == 0)] = label
        log["accepted"] += 1


def _surface(image, fixed, out, baseline, cross):
    """Score broad regions by proximity to supported shapes and local contrast."""
    companion = fill_cross(cross) if cross is not None else None
    x, _, z = np.ogrid[: out.shape[0], : out.shape[1], : out.shape[2]]
    weight = 1 / (1 + abs(z % 5 - 2))
    if companion is not None:
        weight = weight / (weight + 1 / (1 + abs(x % 5 - 2)))
    image = ndi.gaussian_filter(image, 0.5)
    observed = out[fixed]
    signal = image[fixed]
    score = np.full(out.shape, -np.inf, np.float32)
    chosen = np.zeros_like(out)
    classes = []
    for label in np.unique(observed):
        if label in (6, 7):
            continue
        classes.append(int(label))

        # Previously traced paths are locked. Treat unused path predictions
        # in the coarse fills as background so they cannot create bridges.
        def support(volume, label=label):
            mask = volume == label
            if label == 0:
                mask |= (volume == 6) | (volume == 7)
            return ndi.gaussian_filter(mask.astype(np.float32), 1.15, mode="nearest")

        prior = support(baseline)
        if companion is not None:
            prior *= weight
            prior += support(companion) * (1 - weight)
        domain = prior > 0.025
        evidence = signal[observed == label]
        likelihood = 0
        if len(evidence) >= 20:
            centre = np.median(evidence)
            spread = 1.4826 * np.median(abs(evidence - centre))
            if spread > 0:
                likelihood = np.minimum(2.5, 0.3 * ((image[domain] - centre) / spread) ** 2)
        values = np.log(prior[domain]) - likelihood
        score[domain] = np.maximum(score[domain], values)
        chosen[domain] = np.where(score[domain] == values, label, chosen[domain])
    edit = ~fixed & (out == 0)
    out[edit] = chosen[edit]
    return {
        "labels": classes,
        "views": 1 + int(cross is not None),
    }


def _remove_islands(out, fixed, labels):
    """Drop disconnected broad patches with no supporting observation."""
    removed = 0
    split = []
    for label in labels:
        if not label:
            continue
        components, count = ndi.label(out == label)
        if count < 2:
            continue
        anchored = np.zeros(count + 1, dtype=bool)
        anchored[0] = True
        anchored[components[fixed]] = True
        if np.count_nonzero(anchored[1:]) > 1:
            split.append(label)
        removed += int(np.count_nonzero(~anchored))
        out[~anchored[components]] = 0
    return {"removed": removed, "split": split}


def propose(primary, cross, image, baseline):
    out = np.zeros_like(baseline)
    fixed = np.zeros_like(out, dtype=bool)
    out[:, :, PLANES] = primary
    fixed[:, :, PLANES] = True
    if cross is not None:
        out[PLANES] = cross
        fixed[PLANES] = True
    trace = {"accepted": 0, "rejected": 0, "skipped": 0}
    for label in (6, 7):
        _trace(primary, out, fixed, label, trace)
        if cross is not None:
            _trace(cross.T, out.T, fixed.T, label, trace)
    surface = _surface(image, fixed, out, baseline, cross)
    islands = _remove_islands(out, fixed, surface["labels"])
    return out, {"paths": trace, "surfaces": surface, "islands": islands}
