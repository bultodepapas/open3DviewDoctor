"""Competing thin-interface fits and uncertainty-aware graph regularization."""

from dataclasses import dataclass

import companion
import margins
import numpy as np
import twin_fit
from conditional import dot, preserve
from elastic import BOUND, agree, frame
from scipy.sparse.csgraph import connected_components
from stress_gray import neighbours
from unanimous import obstacle
from weak_surface import transport


@dataclass(frozen=True)
class Rule:
    threshold: float
    penalty: float
    local: float
    group: int


# All arms keep the previous reader and fit both hypotheses on identical pixels.
RULES = {
    "layer": Rule(6.0, 0.45, 0.70, 10),
    "contrast": Rule(8.0, 0.45, 0.70, 10),
    "curved": Rule(8.0, 0.55, 0.76, 8),
    "detail": Rule(6.0, 0.55, 0.74, 8),
    "steady": Rule(8.0, 0.62, 0.68, 10),
    "strict": Rule(6.0, 0.72, 0.65, 12),
    "guarded": Rule(8.0, 0.90, 0.70, 12),
}
CAP = margins.CAP


def readings(raw, dual, extra, fixed):
    if (
        dual.shape != raw.shape[:2]
        or fixed.shape != raw.shape[1:2]
        or fixed.dtype != np.bool_
        or dual.dtype != np.bool_
    ):
        raise ValueError("Invalid evidence masks")
    votes, unc, rival = companion.localize(raw, extra, companion.RULES["smooth"])
    pooled = agree(votes)
    usable = (pooled.weight > 0) & ~(dual | rival).any(0) & ~fixed
    active = np.stack([v.weight > 0 for v in votes]) & usable
    return votes, pooled, unc, rival, active


def inspect_sites(refs, views, fixed, raw, dual, extra):
    edges, n = frame(refs[0])
    _, curvature = transport(refs[0].points, n, edges, fixed)
    active = readings(raw, dual, extra, fixed)[-1]
    return np.stack(
        [
            twin_fit.inspect(view, refs[-1].points, n, curvature, e, use)
            for view, e, use in zip(views, extra, active, strict=True)
        ]
    )


def strength(test, active):
    """Require opposing transitions in the same order along the reference normal."""
    if (
        active.ndim != 2
        or active.dtype != np.bool_
        or len(active) < 2
        or test.shape != (*active.shape, twin_fit.FEATURES)
        or not np.isfinite(test).all()
        or (test[..., 5] < 0).any()
        or test[~active].any()
    ):
        raise ValueError("Invalid paired profiles")
    top = np.partition(test[..., :2], -2, axis=0)[-2:]
    return np.where(top[0] > 0, top.sum(0), 0).max(axis=1)


def lock(test, active, method):
    return strength(test, active) >= RULES[method].threshold


def regularize(edges, n, confidence, y, spread, mix):
    """Three anchored Jacobi iterations on a graph with fixed Cauchy weights."""
    i, j = edges.nonzero()
    scale = np.asarray(edges[i, j]).ravel()
    angle = np.clip((dot(n[i], n[j]) - 0.8) / 0.2, 0, 1)
    distance = (y[i] - y[j]) ** 2 / (0.18**2 + spread[i] ** 2 + spread[j] ** 2)
    link = scale * angle * confidence[j] / (1 + distance)
    mass = np.bincount(i, weights=link, minlength=len(y))
    center = y
    for _ in range(3):
        value = np.bincount(i, weights=link * center[j], minlength=len(y))
        local = np.divide(value, mass, out=y.copy(), where=mass > 0)
        center = (1 - mix) * y + mix * local
    return center


def edit(refs, raw, dual, extra, test, method, fixed, *, guard=True):
    rule = RULES[method]
    edges, n = frame(refs[0])
    votes, pooled, unc, rival, active = readings(raw, dual, extra, fixed)
    if len(n) != len(fixed) or np.any(active & ~test.any(axis=2)):
        raise ValueError("Missing paired profiles")
    blocked = lock(test, active, method)
    adjacent = neighbours(edges, votes)
    ambiguous = companion.competing(edges, dual, rival)
    if guard:
        ambiguous |= blocked
    ok = (pooled.weight > 0) & adjacent & ~ambiguous & ~fixed
    support = np.zeros_like(ok)
    if ok.any():
        _, label = connected_components(edges[ok][:, ok], directed=False)
        support[ok] = np.bincount(label)[label] >= rule.group
    y = pooled.shift
    w = np.stack([v.weight for v in votes])
    locations = np.stack([v.shift for v in votes])
    # The marginal and v13 use overlapping samples. Disagreement can only
    # increase uncertainty, never buy precision from a second fit.
    disagreement = (test[..., 4] - locations) ** 2 + test[..., 5] ** 2
    scatter = (locations - y) ** 2 + np.where(active, np.maximum(unc, disagreement), unc)
    spread = np.sqrt((w * scatter).sum(0) / np.maximum(1e-12, w.sum(0)))
    center = regularize(edges, n, support * pooled.weight, y, spread, rule.local)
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
