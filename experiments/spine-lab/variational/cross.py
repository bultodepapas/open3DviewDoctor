"""Use neighbouring and intersecting-slice predictions to limit a measured contour update."""

from dataclasses import dataclass

import cross_read
import margins
import numpy as np
from conditional import preserve
from elastic import frame
from unanimous import obstacle
from weak_surface import transport

CAP = margins.CAP


@dataclass(frozen=True)
class Rule:
    lower: float
    fallback: float
    mix: float


RULES = {
    "relay": Rule(0.40, 0.82, 0.75),
    "bridge": Rule(0.60, 0.72, 0.90),
    "intersect": Rule(0.90, 0.70, 0.85),
    "sparse": Rule(0.68, 0.88, 1.0),
    "bound": Rule(1.25, 0.65, 1.0),
    "shared": Rule(0.52, 0.67, 0.68),
}


def sample(refs, views, prior, fixed):
    """Never open a gate closed by the local two-acquisition reader."""
    edges, n = frame(refs[0])
    _, curve = transport(refs[0].points, n, edges, fixed)
    use = prior.allowed
    raw = np.zeros((len(use), len(views), 3, 5))
    raw[use] = cross_read.observe(views, refs[-1].points[use], n[use], curve[use])
    axes = np.stack([view.image.direction[:, 2] for view in views])
    return raw, axes


def context(prior, raw, axes):
    """Hold one central observation out of each auxiliary local prediction."""
    n = len(prior.allowed)
    k = len(prior.votes)
    if (
        raw.shape != (n, k, 3, 5)
        or axes.shape != (k, 3)
        or not np.isfinite(raw).all()
        or not np.allclose(np.linalg.norm(axes, axis=1), 1.0, atol=1.0e-5)
        or raw[~prior.allowed].any()
        or (raw[..., 3] < 0).any()
        or not np.array_equal(abs(raw[..., 4]), (raw[..., 3] > 0).astype(float))
    ):
        raise ValueError("Invalid contextual evidence")
    ids = np.flatnonzero(prior.allowed)
    output = np.zeros((n, 5))
    if not len(ids):
        return output
    samples = cross_read.screen(raw[ids])
    sign = samples[:, :, :, 4]
    # A reversal across slices in a single stack breaks local correspondence.
    conflict = (sign.min(2) < 0) & (sign.max(2) > 0)
    samples[conflict] = 0
    active = samples[:, :, :, 3] > 0
    votes = np.stack([v.weight[ids] for v in prior.votes], axis=1)
    bracket = active[:, :, 0] & active[:, :, 2]
    side = active[:, :, 0] | active[:, :, 2]
    # Prioritize both neighbours, then a single side, then direct evidence.
    quality = 4.0 * bracket + 2.0 * side + votes
    primary = np.where(votes > 0, quality, -1).argmax(1)
    row = np.arange(len(ids))
    samples[row, primary, 1] = 0
    present = (samples[:, :, :, 3] > 0).any(2)
    transverse = np.abs(axes[primary] @ axes.T) < 0.65
    other = (transverse & present).any(1)
    available = side[row, primary] & (present.sum(1) >= 2)
    mu, sd = cross_read.predict(samples)
    output[ids] = np.column_stack((mu, sd, available, bracket[row, primary], other))
    return output


def edit(refs, prior, info, method, *, guard=True):
    if (
        info.shape != (len(prior.allowed), 5)
        or not np.isfinite(info).all()
        or info[~prior.allowed].any()
    ):
        raise ValueError("Unmatched interpolation")
    rule = RULES[method]
    goal = prior.lower + prior.upper
    mu, sd, available, both, crossing = info.T
    if (sd < 0).any() or not np.isin(info[:, 2:], [0.0, 1.0]).all():
        raise ValueError("Invalid interpolation uncertainty")
    ok = (available > 0) & (sd < 0.36) & ((both + crossing) > 0) & guard
    # Only reduce the existing signed interval. In the absence of qualifying
    # interpolation use the same fallback as in the ablation.
    bound = np.abs(goal)
    projected = np.clip(np.sign(goal) * mu - rule.lower * sd, 0, bound)
    mix = rule.mix * np.where((both * crossing) > 0, 1.0, 0.8)
    update = np.where(
        ok, (1 - mix) * rule.fallback * bound + mix * projected, rule.fallback * bound
    )
    allowed = prior.allowed & (update > 0.004)
    target = np.where(allowed, np.sign(goal) * update, 0)
    lo, hi = np.minimum(target, 0), np.maximum(target, 0)
    edges, n = frame(refs[0])
    step = preserve(refs, refs[-1], obstacle(edges, lo, hi, target)[:, None] * n)
    margins.verify(refs, prior, step)
    return margins.Decision(step, allowed, prior.adjacent, lo, hi, prior.votes, prior.support)
