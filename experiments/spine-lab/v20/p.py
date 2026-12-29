"""V20P. Build one family on an empty canvas, then lock it before the next pass."""

import numpy as np
from protocol20 import GROUPS, NAMES, PLANES, fill_cross
from scipy import ndimage as ndi

# Prefer the view resolving the short dimension of each family. Tubes are
# usually well sampled across their width in the primary planes.
AXIAL_WEIGHT = (0.42, 0.18, 0.91, 0.78, 0.5)


def _piece(key, weight, axial, lateral, fixed, observed, pixels, occupied):
    a, b = axial == key, lateral == key
    known = observed == key
    field = weight * a.astype(np.float32) + (1 - weight) * b
    field[fixed] = known[fixed]
    shape = ndi.gaussian_filter(field, 0.8)
    # Restrict intensity refinement to exposed walls of this piece. A bright
    # neighbour should never enlarge a piece across a shared interface.
    external = ((axial == 0) | a) & ((lateral == 0) | b)
    external = ndi.binary_erosion(external)
    core = known & (shape > 0.65)
    background = fixed & (observed == 0) & external & (shape < 0.04)
    support = ndi.binary_dilation(a | b | known)
    score = 0.65 * shape + 0.35 * field
    if core.sum() >= 8 and background.sum() >= 8:
        lower, upper = np.median(pixels[background]), np.median(pixels[core])
        noise = np.median(abs(pixels[background] - lower))
        if np.isfinite(upper - lower) and abs(upper - lower) > 6 * noise:
            # Compare signal with any exposed shell even if the two interpolants
            # agree. Suppress updates where either neighbouring label is present.
            value = np.clip((pixels - lower) / (upper - lower), 0, 1)
            # Stop using intensities around an observed disagreement. A misplaced
            # signal can otherwise drag a whole contour across the frozen planes.
            conflicts = fixed & support & external & (np.abs(value - known) > 0.8)
            blocked = (
                ndi.uniform_filter(conflicts.astype(np.float32), size=9, mode="constant")
                > 1.5 / 729
            )
            shell = external & support & ~fixed & ~blocked
            score[shell] = 0.26 * shape[shell] + 0.74 * value[shell]
    proposal = ((score >= 0.49) & support & ~fixed & ~occupied) | known
    # Only keep components grounded in observations. Never join disconnected
    # anchors merely because the illustrative family usually has one part.
    indices, count = ndi.label(proposal)
    keep = np.zeros(count + 1, dtype=bool)
    keep[indices[known]] = True
    keep[0] = False
    return keep[indices]


def passes(primary, cross, image, baseline):
    lateral = fill_cross(cross) if cross is not None else baseline
    observed = np.full(baseline.shape, -1, dtype=np.int16)
    observed[:, :, PLANES] = primary
    if cross is not None:
        if not np.array_equal(primary[PLANES], cross[:, :, PLANES]):
            raise ValueError("Conflicting primary and complementary samples")
        observed[PLANES] = cross
    fixed = observed >= 0
    built = np.zeros_like(baseline)
    for family, keys, weight in zip(NAMES, GROUPS, AXIAL_WEIGHT, strict=True):
        log = {"family": family, "built": [], "omitted": []}
        for key in keys:
            evidence = np.where(observed == key)
            if not len(evidence[0]):
                log["omitted"].append(key)
                continue
            box = tuple(
                slice(max(0, int(axis.min()) - 6), int(axis.max()) + 7) for axis in evidence
            )
            view = built[box]
            piece = _piece(
                key,
                weight,
                baseline[box],
                lateral[box],
                fixed[box],
                observed[box],
                image[box],
                view != 0,
            )
            if np.any(view[piece]):
                raise ValueError("A later part tried to overwrite a locked part")
            view[piece] = key
            log["built"].append(
                {"label": key, "cells": int(piece.sum()), "components": int(ndi.label(piece)[1])}
            )
        snapshot = built.copy()
        snapshot.flags.writeable = False
        yield snapshot, log


def propose(primary, cross, image, baseline):
    stages = []
    for labels, log in passes(primary, cross, image, baseline):
        stages.append(log)
    return labels, {"passes": stages}
