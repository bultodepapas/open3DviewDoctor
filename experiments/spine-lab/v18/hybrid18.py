"""V18L. Build the primary-only checkpoint before considering a second view."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from scipy import ndimage as ndi

V17 = Path(__file__).resolve().parents[1] / "v17"
sys.path.insert(0, str(V17))

import i
import j
import k
from protocol17 import LABELS, PLANES


def _transitions(line):
    """Unique, directed transitions, with repeated pairs excluded as ambiguous."""
    pairs = {}
    for z in np.flatnonzero(line[1:] != line[:-1]):
        pair = int(line[z]), int(line[z + 1])
        pairs[pair] = None if pair in pairs else int(z)
    return {p: z for p, z in pairs.items() if z is not None}


def _conflict(left, right, observed, step, pitch):
    # Compare only transitions supported by both anchors. Evaluate in integer
    # fifths of a grid step, avoiding threshold jitter at the quantisation bound.
    shared = left.keys() & right.keys()
    if len(shared) < 2:
        return False
    if tuple(left) == tuple(right) and tuple(left) != tuple(observed):
        return True
    if not shared <= observed.keys():
        return True
    offsets = [pitch * observed[p] - ((pitch - step) * left[p] + step * right[p]) for p in shared]
    # The two bounding samples and the new observation are quantised. A
    # coherent displacement of multiple transitions is stronger than one edge.
    return (
        any(abs(d) > pitch for d in offsets)
        or max(sum(sign * d >= pitch for d in offsets) for sign in (-1, 1)) >= 2
    )


def _votes(left, right, observed, step, pitch):
    """Directed edges that moved by at least one cell in a given direction."""
    shared = left.keys() & right.keys() & observed.keys()
    offsets = {p: pitch * observed[p] - (pitch - step) * left[p] - step * right[p] for p in shared}
    return {sign: {p for p, d in offsets.items() if sign * d >= pitch} for sign in (-1, 1)}


def local_veto(primary, cross, *, selective=False):
    """Detect displaced profiles off the shared lines. No access to the stress mask."""
    pitch = PLANES.step
    anchors = np.arange(cross.shape[0])[PLANES]
    rows = np.arange(primary.shape[1])[PLANES]
    bad = np.zeros((cross.shape[0], primary.shape[1]), dtype=bool)
    for col, y in enumerate(rows):
        edges = [_transitions(line) for line in primary[:, y]]
        for n, x in enumerate(anchors[:-1]):
            previous = {-1: set(), 1: set()}
            for step in range(1, pitch):
                observed = _transitions(cross[x + step, col])
                if selective:
                    # M requires the same two edges and sign at neighbouring X positions.
                    current = _votes(edges[n], edges[n + 1], observed, step, pitch)
                    bad_column = any(len(current[s] & previous[s]) >= 2 for s in (-1, 1))
                    previous = current
                else:
                    bad_column = _conflict(edges[n], edges[n + 1], observed, step, pitch)
                if bad_column:
                    bad[x + 1 : x + pitch, y] = True
                    break
    # The secondary cubic interpolant uses up to two intervals on each side.
    return ndi.maximum_filter1d(bad, 4 * pitch - 1, axis=1, mode="constant")


def protect(anchors, cross, prior, proposed, *, selective=False):
    """Keep the primary-only result in suspect intervals and recheck connectivity."""
    if np.array_equal(prior, proposed):
        return prior.copy(), {"action": "no_secondary_change", "blocked": 0, "retained": 0}
    veto = local_veto(anchors, cross, selective=selective)
    blocked = int(np.count_nonzero((proposed != prior)[veto]))
    # Keep rejected columns out of the secondary interpolation and gradients.
    # Substitute the prior for calculation only. Lock that entire zone again
    # after the second pass, even if a direct cross sample was available.
    action = "unchanged_proposal"
    if veto.any():
        clean = np.where(veto[:, PLANES, None], prior[:, PLANES], cross)
        proposed, retry = k.propose(anchors, None, clean, prior)
        if retry["abstained"]:
            return prior.copy(), {
                "action": "retry_fallback",
                "blocked": blocked,
                "reason": retry["reason"],
                "retained": 0,
            }
        action = "local_fallback"
    selected = np.where(veto[:, :, None], prior, proposed)
    for label in (0, *LABELS):
        if ndi.label(prior == label)[1] != ndi.label(selected == label)[1]:
            selected = prior.copy()
            action = "connectivity_fallback"
            break
    return selected, {
        "action": action,
        "blocked": blocked,
        "retained": int(np.count_nonzero(selected != prior)),
    }


def checkpoints(primary, image, cross, baseline, *, followup=False):
    """Return frozen checkpoints for ablation. The only editable anchors belong to I."""
    first, note_i = i.propose(primary, image, None, baseline)
    anchors = first[PLANES].copy()
    anchors.flags.writeable = False
    single, note_j = j.propose(anchors, None, None, first)
    unguarded, note_k = k.propose(anchors, None, cross, single)
    guarded, note_l = protect(anchors, cross, single, unguarded)
    stages = {
        "i": (first, note_i),
        "ij": (single, note_j),
        "ijk": (unguarded, note_k),
        "l": (guarded, note_l),
    }
    if followup:
        stages["m"] = protect(anchors, cross, single, unguarded, selective=True)
    for labels, _ in stages.values():
        if not np.array_equal(labels[PLANES], anchors):
            raise ValueError("Hybrid changed an anchor after the mask stage")
        labels.flags.writeable = False
    return stages
