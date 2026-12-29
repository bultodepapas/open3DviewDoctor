"""Consensus on fresh native margin evidence, with separate sampling and geometric vetoes."""

from dataclasses import dataclass

import branches
import numpy as np
from conditional import dot, preserve, supported_components
from elastic import BOUND, Evidence, agree, frame
from margin_reader import N_FEATURES, read
from stress_gray import neighbours
from unanimous import obstacle
from weak_surface import transport

CAP = 0.14
RULES = {
    # contrast to noise, minimum partial R², maximum relative drift, maximum sigma, cap
    "selective": (6.0, 0.68, 0.40, 0.20, 0.14),
    "joint": (4.5, 0.53, 0.50, 0.25, 0.14),
    "pooled": (2.8, 0.46, 0.35, 0.30, 0.14),
    "shrink": (2.8, 0.46, 0.35, 0.30, 0.14),
    "tight": (2.8, 0.46, 0.35, 0.30, 0.14),
    "soft": (1.55, 0.29, 0.40, 0.34, 0.14),
    "adaptive": (1.9, 0.35, 0.34, 0.30, 0.14),
    "broad": (2.8, 0.46, 0.35, 0.30, 0.14),
}
SHRINK = {"pooled": 0.20, "shrink": 0.50, "tight": 0.85, "adaptive": 0.52}
ARMS = ("eleven", "reuse", "box", "average", *RULES)


def sample(refs, views, blocked):
    edges, n = frame(refs[0])
    _, curvature = transport(refs[0].points, n, edges, blocked)
    points = refs[-1].points
    raw = np.stack([read(view, points, n, curvature, blocked) for view in views])
    dual = np.stack([branches.read(view, points, n, blocked).pair for view in views])
    return raw, dual


def evidence(raw, method):
    if (
        raw.ndim != 4
        or raw.shape[2:] != (2, N_FEATURES)
        or len(raw) < 2
        or not np.isfinite(raw).all()
    ):
        raise ValueError("Invalid margin fits")
    if method not in ARMS[2:]:
        raise ValueError("Unknown profile rule")
    contrast, partial, drift, sd, _ = RULES.get(method, RULES["joint"])
    shift, amp, quality, slope, spread, support, outer = raw.transpose(3, 0, 1, 2)
    passed = (
        (support > 3.2)
        & (outer > 0.55)
        & (outer < 1.45)
        & (np.abs(amp) >= contrast)
        & (quality >= partial)
        & (slope <= drift)
        & (spread <= sd)
        & (np.abs(shift) < 1.38)
    )
    valid = (
        passed.all(2)
        & (np.abs(shift[:, :, 0] - shift[:, :, 1]) <= 0.20)
        & (amp[:, :, 0] * amp[:, :, 1] > 0)
    )
    if method == "box":
        valid = passed[:, :, 0]
    location = shift[:, :, 0] if method == "box" else shift.mean(2)
    strength = quality.min(2) / (1 + (spread.max(2) / 0.18) ** 2)
    if method == "box":
        strength = quality[:, :, 0] / (1 + (spread[:, :, 0] / 0.18) ** 2)
    votes = [
        Evidence(np.where(g, d, 0), np.where(g, w, 0))
        for d, w, g in zip(location, strength, valid, strict=True)
    ]
    return votes, valid


@dataclass
class Decision:
    step: np.ndarray
    allowed: np.ndarray
    adjacent: np.ndarray
    lower: np.ndarray
    upper: np.ndarray
    votes: list
    support: np.ndarray


def ambiguous(edges, dual):
    # A valid two-step fit here or two such neighbours veto the single-edge reading.
    if dual.ndim != 2 or dual.shape[1] != edges.shape[0] or dual.dtype != np.bool_:
        raise ValueError("Invalid transition mask")
    pair = dual.any(0)
    return pair | ((edges > 0).astype(float) @ pair.astype(float) >= 2)


def limits(edges, raw, method, blocked, anchor, dual):
    if (
        dual.shape != raw.shape[:2]
        or blocked.shape != (edges.shape[0],)
        or blocked.dtype != np.bool_
        or not np.isfinite(anchor).all()
    ):
        raise ValueError("Invalid margin constraints")
    votes, valid = evidence(raw, method)
    pooled = agree(votes)
    adjacent = neighbours(edges, votes)
    initial = ~blocked & (pooled.weight > 0) & adjacent
    if method in RULES:
        initial &= ~ambiguous(edges, dual)
    cap = RULES.get(method, RULES["joint"])[-1]
    shift = raw[:, :, :, 0]
    if method in ("box", "average") or method in SHRINK:
        weights = np.stack([v.weight for v in votes])
        scatter = ((shift - pooled.shift[None, :, None]) ** 2 + raw[:, :, :, 4] ** 2).mean(2)
        variance = (weights * scatter).sum(0) / np.maximum(weights.sum(0), 1e-10)
        reduction = SHRINK.get(method, 0) * np.sqrt(variance)
        x = np.sign(pooled.shift) * np.clip(np.abs(pooled.shift) - reduction, 0, cap)
        lower, upper = np.minimum(x, 0), np.maximum(x, 0)
    else:
        # Intersect all active estimates from both slice profiles, including a dissenting third view.
        lower = np.where(valid[:, :, None], np.clip(shift, -cap, 0), -cap).max(axis=(0, 2))
        upper = np.where(valid[:, :, None], np.clip(shift, 0, cap), cap).min(axis=(0, 2))
    lower = np.maximum(lower, np.minimum(0, -BOUND + 0.0005 - anchor))
    upper = np.minimum(upper, np.maximum(0, BOUND - 0.0005 - anchor))
    supported = supported_components(edges, initial)
    if method in RULES and supported.any():
        from scipy.sparse.csgraph import connected_components

        _, labels = connected_components(edges[supported][:, supported], directed=False)
        supported[supported] = np.bincount(labels)[labels] >= 14
    allowed = supported & (upper - lower > 0.004)
    return (
        votes,
        adjacent,
        supported,
        allowed,
        np.where(allowed, lower, 0),
        np.where(allowed, upper, 0),
    )


def edit(refs, raw, method, blocked, dual):
    edges, n = frame(refs[0])
    anchor = dot(refs[-1].points - refs[0].points, n)
    votes, adjacent, support, allowed, lo, hi = limits(edges, raw, method, blocked, anchor, dual)
    x = obstacle(edges, lo, hi, lo + hi)
    step = preserve(refs, refs[-1], x[:, None] * n)
    return Decision(step, allowed, adjacent, lo, hi, votes, support)


def verify(refs, decision, delta, tol=1e-9):
    _, n = frame(refs[0])
    change = dot(delta, n)
    if (
        not np.isfinite(delta).all()
        or delta[~decision.allowed].any()
        or np.any(change < decision.lower - tol)
        or np.any(change > decision.upper + tol)
        or np.any(np.linalg.norm(delta - change[:, None] * n, axis=1) > tol)
        or not np.all(np.abs(change) <= CAP + tol)
    ):
        raise ValueError("Invalid margin motion")
