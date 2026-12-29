"""Acquired-plane localization with explicit competition, width and direction checks."""

from dataclasses import dataclass

import margins
import numpy as np
from conditional import dot, preserve
from elastic import BOUND, Evidence, agree, frame
from profile_fit import FEATURES, refine
from scipy.sparse.csgraph import connected_components
from stress_gray import neighbours
from unanimous import obstacle
from weak_surface import transport


@dataclass(frozen=True)
class Rule:
    gate: str
    penalty: float
    mix: float
    group: int
    local: float
    veto: float = 3.5


RULES = {
    "standard": Rule("shrink", 0.50, 0.5, 14, 0.30),
    "smooth": Rule("shrink", 0.45, 0.7, 10, 0.65),
    "wide": Rule("adaptive", 0.36, 0.45, 10, 0.55),
    "balanced": Rule("soft", 0.38, 0.25, 12, 0.38),
    "cautious": Rule("shrink", 0.70, 0.3, 14, 0.65),
    "recover": Rule("adaptive", 0.55, 0.45, 10, 0.55),
    "sensitive": Rule("soft", 0.55, 0.4, 10, 0.6),
    "compact": Rule("adaptive", 0.5, 0.45, 6, 0.65),
    "precise": Rule("shrink", 0.43, 0.25, 10, 0.75),
}
CAP = margins.CAP


def sample(refs, views, fixed):
    raw, dual = margins.sample(refs, views, fixed)
    edges, n = frame(refs[0])
    _, curvature = transport(refs[0].points, n, edges, fixed)
    _, use = margins.evidence(raw, "soft")
    refine_mask = use & (use.sum(0) >= 2) & ~fixed
    extra = np.stack(
        [
            refine(view, refs[-1].points, n, curvature, f, g)
            for view, f, g in zip(views, raw, refine_mask, strict=True)
        ]
    )
    return raw, dual, extra


def localize(raw, extra, rule):
    if extra.shape != (*raw.shape[:2], FEATURES) or not np.isfinite(extra).all():
        raise ValueError("Invalid extra step fits")
    first, usable = margins.evidence(raw, rule.gate)
    shift = np.stack([v.shift for v in first])
    weight = np.stack([v.weight for v in first])
    z, d, sd, width, expected, amp, rms, drift = extra.transpose(2, 0, 1)
    if (np.minimum.reduce([z, sd, width, expected, rms, drift]) < 0).any() or (
        (width < 0.65 * expected - 1e-9) | (width > 2.35 * expected + 1e-9)
    ).any():
        raise ValueError("Invalid profile scale")
    # Check both fits before replacing any vote. The two fits use overlapping pixels.
    refined = usable & (expected > 0) & (amp * raw[:, :, 0, 1] > 0) & (np.abs(d - shift) <= 0.36)
    refined &= (sd <= 0.34) & (np.abs(amp) >= 1.8) & (rms < 2.8) & (drift <= 0.60)
    mix = rule.mix
    loc = shift + mix * (d - shift)
    unc = np.maximum(sd, raw[:, :, :, 4].max(2)) ** 2 + mix * (1 - mix) * (d - shift) ** 2
    unc += ((raw[:, :, 0, 0] - raw[:, :, 1, 0]) / 2) ** 2
    weight *= 1 / (1 + unc / 0.04)
    votes = [
        Evidence(np.where(g, x, 0), np.where(g, w, 0))
        for g, x, w in zip(refined, loc, weight, strict=True)
    ]
    return votes, unc, usable & (z >= rule.veto)


def competing(edges, dual, rival):
    """Retain direct vetoes and withhold islands surrounded by double readings."""
    together = dual | rival
    flagged = margins.ambiguous(edges, together)
    a = (edges > 0).astype(float)
    degree = np.maximum(1, a.sum(1).A1)
    density = together.any(0).astype(float)
    for _ in range(4):
        density = 0.20 * density + 0.80 * (a @ density) / degree
    return flagged | (density >= 0.12)


def edit(refs, raw, dual, extra, method, fixed, *, guard=True):
    rule = RULES[method]
    edges, n = frame(refs[0])
    if (
        dual.shape != raw.shape[:2]
        or fixed.shape != (len(n),)
        or fixed.dtype != np.bool_
        or dual.dtype != np.bool_
    ):
        raise ValueError("Invalid evidence masks")
    votes, unc, rival = localize(raw, extra, rule)
    pooled = agree(votes)
    adjacent = neighbours(edges, votes)
    ambiguous = competing(edges, dual, rival) if guard else margins.ambiguous(edges, dual)
    ok = (pooled.weight > 0) & adjacent & ~ambiguous & ~fixed
    support = np.zeros_like(ok)
    if ok.any():
        _, label = connected_components(edges[ok][:, ok], directed=False)
        support[ok] = np.bincount(label)[label] >= rule.group
    y = pooled.shift
    w = np.stack([v.weight for v in votes])
    scatter = (np.stack([v.shift for v in votes]) - y) ** 2 + unc
    spread = np.sqrt((w * scatter).sum(0) / np.maximum(1e-12, w.sum(0)))
    # Neighbours provide regularization only. Project the final request back onto the
    # direction and magnitude supported by this site's own pooled acquisitions.
    confidence = support * pooled.weight
    i, j = edges.nonzero()
    cosine = dot(n[i], n[j])
    scale = np.asarray(edges[i, j]).ravel()
    link = scale * np.clip((cosine - 0.8) / 0.2, 0, 1) * confidence[j]
    mass = np.bincount(i, weights=link, minlength=len(n))
    value = np.bincount(i, weights=link * y[j], minlength=len(n))
    local = (value + 0.1 * confidence * y) / np.maximum(mass + 0.1 * confidence, 1e-10)
    center = (1 - rule.local) * y + rule.local * local
    guide = np.minimum(np.sign(y) * center, np.abs(y))
    amount = np.clip(guide - rule.penalty * spread, 0, CAP)
    anchor = dot(refs[-1].points - refs[0].points, n)
    amount = np.clip(amount, 0, np.maximum(0, BOUND - 0.0005 - np.sign(y) * anchor))
    allowed = support & (amount > 0.004)
    goal = np.where(allowed, np.sign(y) * amount, 0)
    lo, hi = np.minimum(goal, 0), np.maximum(goal, 0)
    x = obstacle(edges, lo, hi, goal)
    step = preserve(refs, refs[-1], x[:, None] * n)
    return margins.Decision(step, allowed, adjacent, lo, hi, votes, support)
