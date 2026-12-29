"""Disjoint correction of the earlier long-profile pass under per-view monotonicity."""

from dataclasses import dataclass

import numpy as np
from conditional import dot, preserve
from elastic import BOUND, agree, frame

CAP = 0.14


def interval(votes, prior):
    """Intersect the closed intervals between the current value and each usable target."""
    weight = np.stack([vote.weight for vote in votes])
    d = np.stack([vote.shift for vote in votes])
    if not (
        np.isfinite(weight).all()
        and np.isfinite(d).all()
        and np.isfinite(prior).all()
        and np.all(weight >= 0)
    ):
        raise ValueError("Invalid vote")
    residual = d - prior
    active = weight > 0
    lo = np.where(active, np.clip(residual, -CAP, 0), -CAP).max(axis=0)
    hi = np.where(active, np.clip(residual, 0, CAP), CAP).min(axis=0)
    # Leave margin for the final float32 round trip.
    hi = np.minimum(hi, np.maximum(0, BOUND - 0.0005 - prior))
    lo = np.maximum(lo, np.minimum(0, -BOUND + 0.0005 - prior))
    valid = (agree(votes).weight > 0) & (hi - lo > 0.002)
    return np.where(valid, lo, 0), np.where(valid, hi, 0)


def obstacle(edges, lower, upper, target):
    """Projected Jacobi for 1/2 ||x-g||² + lambda/2 xᵀ L x with Dirichlet zeros."""
    active = np.flatnonzero(upper > lower)
    value = np.zeros(len(target))
    if not len(active):
        return value
    scale = 0.18
    diagonal = 1 + scale * edges.sum(axis=1).A1[active]
    sub = scale * edges[active][:, active]
    gap = 1 / diagonal.max()
    current = value[active]
    for _ in range(1 + int(np.ceil(np.log(2e9) / gap))):
        nxt = np.clip((target[active] + sub @ current) / diagonal, lower[active], upper[active])
        if np.max(np.abs(nxt - current)) <= 1e-8 * gap:
            value[active] = nxt
            return value
        current = nxt
    raise ValueError("Unresolved constrained update")


@dataclass
class Correction:
    step: np.ndarray
    allowed: np.ndarray
    prior: np.ndarray
    lower: np.ndarray
    upper: np.ndarray


def correct(refs, votes, admitted, protected):
    origin, parent = refs[0], refs[-1]
    edges, normal = frame(origin)
    prior = dot(parent.points - origin.points, normal)
    lower, upper = interval(votes, prior)
    allowed = admitted & ~protected & (upper > lower)
    lower, upper = (np.where(allowed, b, 0) for b in (lower, upper))
    # Every interval contains zero and ends at or before the nearest target.
    increment = obstacle(edges, lower, upper, lower + upper)
    step = preserve(refs, parent, increment[:, None] * normal)
    verify(refs, step, votes, allowed, 1e-9)
    return Correction(step, allowed, prior, lower, upper)


def verify(refs, step, votes, allowed, tolerance):
    if step[~allowed].any() or not np.isfinite(step).all():
        raise ValueError("Invalid correction outside permission")
    _, normal = frame(refs[0])
    anchor = dot(refs[-1].points - refs[0].points, normal)
    lo, hi = interval(votes, anchor)
    dx = dot(step, normal)
    if (
        np.any(dx < lo - tolerance)
        or np.any(dx > hi + tolerance)
        or np.any(np.linalg.norm(step - dx[:, None] * normal, axis=1) > tolerance)
    ):
        raise ValueError("Overshoot or tangential correction")


def coverage(parent, sites):
    """Barycentric area share, independent of point count on the whole part."""
    area = np.linalg.norm(parent.area_vectors(), axis=1)
    return float(np.average(sites[parent.triangles].mean(1), weights=area))


def combine(refs, edit, sites, proposal):
    """The two proposals are disjoint. Recheck area along the joint path."""
    if np.any(edit.allowed & sites) or proposal[~sites].any():
        raise ValueError("Overlapping or unsupported motion")
    use = sites & (coverage(refs[-1], sites) >= 0.08)
    delta = edit.step.copy()
    delta[use] = proposal[use]
    return use, preserve(refs, refs[-1], delta)
