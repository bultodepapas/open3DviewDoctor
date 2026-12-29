"""Two lab-only alternatives for an isolated disagreement at an internal interface."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from scipy.ndimage import binary_erosion

LAB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LAB / "v18"))

from hybrid18 import _transitions, checkpoints, k, local_veto, protect
from protocol17 import LABELS, PLANES


def disputes(prior, cross):
    """Yield half-open Z bands where IJ and the observed plane disagree at just one edge."""
    pitch = PLANES.step
    xs = np.arange(prior.shape[0])[PLANES]
    ys = np.arange(prior.shape[1])[PLANES]
    veto = local_veto(prior[PLANES], cross, selective=True)
    for col, y in enumerate(ys):
        edges = [_transitions(line) for line in prior[PLANES, y]]
        for index, start in enumerate(xs[:-1]):
            left, right = edges[index : index + 2]
            for step in range(1, pitch):
                x = start + step
                if veto[x, y]:
                    continue
                observed = _transitions(cross[x, col])
                shared = left.keys() & right.keys() & observed.keys()
                expected = {p: ((pitch - step) * left[p] + step * right[p]) for p in shared}
                outliers = [p for p in shared if abs(pitch * observed[p] - expected[p]) > pitch]
                if len(outliers) != 1 or 0 in outliers[0]:
                    continue
                pair = outliers[0]
                anchor = _transitions(prior[x, y]).get(pair)
                if anchor is None or abs(pitch * anchor - expected[pair]) > pitch:
                    continue
                lo, hi = sorted([anchor + 1, observed[pair] + 1])
                old = prior[x, y, lo:hi]
                new = cross[x, col, lo:hi]
                if not len(old) or np.any(old != old[0]) or np.any(new != new[0]):
                    continue
                if {int(old[0]), int(new[0])} == set(pair):
                    yield int(x), col, int(y), lo, hi


def calibration(prior, cross, signal, col, y):
    """Estimate levels only from agreeing interiors on shared acquisition lines."""
    if signal is None:
        return {}
    primary = prior[PLANES, y]
    other = cross[PLANES, col]
    samples = signal[PLANES, col]
    levels = {}
    for n in LABELS:
        agree = (primary == n) & (other == n)
        core = binary_erosion(agree, structure=np.ones((1, 3), dtype=bool))
        values = samples[core & np.isfinite(samples)]
        if values.size >= 6:
            centre = float(np.median(values))
            scale = float(1.4826 * np.median(np.abs(values - centre)))
            levels[n] = centre, scale
    return levels


def vote(levels, primary, secondary, pixels):
    """Require separation and a winner. An inconclusive contest remains unresolved."""
    if primary not in levels or secondary not in levels or not np.isfinite(pixels).all():
        return "unresolved"
    p, ps = levels[primary]
    s, ss = levels[secondary]
    if abs(p - s) <= 5 * max(ps, ss):
        return "unresolved"
    fraction = (float(np.mean(pixels)) - p) / (s - p)
    if -0.5 <= fraction < 0.35:
        return "primary"
    if 0.65 < fraction <= 1.5:
        return "secondary"
    return "unresolved"


def revise(prior, cross, signal, bands, parent, *, use_signal):
    """Replace only disputed samples, then run the unchanged K and M checks again."""
    note = {
        "flagged": len(bands),
        "primary": 0,
        "secondary": 0,
        "unresolved": 0,
        "bands": [],
        "replaced": 0,
        "action": "keep_m",
    }
    if not bands:
        return parent, note
    revised = cross.copy()
    cache = {}
    for x, col, y, lo, hi in bands:
        outcome = "geometry"
        if use_signal:
            if col not in cache:
                cache[col] = calibration(prior, cross, signal, col, y)
            outcome = vote(
                cache[col],
                int(prior[x, y, lo]),
                int(cross[x, col, lo]),
                signal[x, col, lo:hi] if signal is not None else None,
            )
            note[outcome] += 1
        note["bands"].append([x, y, lo, hi, outcome])
        # In ambiguous bands IJ is a placeholder. Never score it as a signal decision.
        if outcome != "secondary":
            revised[x, col, lo:hi] = prior[x, y, lo:hi]
            note["replaced"] += hi - lo
    if not note["replaced"]:
        return parent, note
    proposal, retry = k.propose(prior[PLANES], None, revised, prior)
    if retry["abstained"]:
        note.update(action="retry_prior", reason=retry["reason"])
        return prior, note
    selected, details = protect(prior[PLANES], revised, prior, proposal, selective=True)
    note.update(action="rerun", protection=details)
    return selected, note


def compare(primary, image, cross, baseline, signal):
    """No seed, scenario, dense truth or scoring region enters a candidate."""
    if signal is not None and (cross is None or signal.shape != cross.shape):
        raise ValueError("Secondary image and labels must share a grid")
    stages = checkpoints(primary, image, cross, baseline, followup=True)
    prior = stages["ij"][0]
    parent, info = stages["m"]
    allowed = not stages["ijk"][1]["abstained"] and info["action"] in (
        "unchanged_proposal",
        "local_fallback",
    )
    bands = list(disputes(prior, cross)) if allowed else []
    result = {name: stages[name] for name in ("ij", "l", "m")}
    for arm in ("n", "o"):
        labels, note = revise(
            prior, cross, signal if arm == "o" else None, bands, parent, use_signal=arm == "o"
        )
        if not allowed:
            note["action"] = "upstream_fallback"
            note["reason"] = (
                stages["ijk"][1]["reason"] if stages["ijk"][1]["abstained"] else info["action"]
            )
        if not np.array_equal(labels[PLANES], prior[PLANES]):
            raise ValueError("Edited a frozen primary plane")
        labels.flags.writeable = False
        result[arm] = labels, note
    return result
