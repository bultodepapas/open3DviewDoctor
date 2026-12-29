"""Signed contour synthesis from native local fits, tangent quadratics and bracketing views."""

from dataclasses import dataclass

import cross
import cross_read
import fusion_geometry
import fusion_sites
import margins
import numpy as np
import twin
from conditional import dot, preserve
from elastic import BOUND, agree, frame
from unanimous import obstacle


@dataclass(frozen=True)
class Rule:
    penalty: float
    curvature: float
    mix: float
    spread: float
    slope: float = 1.0


RULES = {
    "target": Rule(1.2, 0.12, 0.75, 0.55),
    "joined": Rule(1.65, 0.12, 0.75, 0.55),
    "fast": Rule(1.60, 0.23, 0.83, 0.56, 2.4),
    "flex": Rule(1.72, 0.20, 0.80, 0.55, 2.2),
    "sharp": Rule(1.85, 0.23, 0.84, 0.54, 3.0),
    "shape": Rule(1.90, 0.26, 0.83, 0.48, 3.0),
    "precise": Rule(2.12, 0.22, 0.85, 0.51, 4.0),
    "pure": Rule(1.90, 0.23, 1.0, 0.50, 2.5),
    "tangent": Rule(1.96, 0.22, 0.92, 0.50, 2.7),
    "focus": Rule(1.68, 0.20, 0.97, 0.54, 2.4),
    "robust": Rule(2.15, 0.22, 0.95, 0.50, 2.8),
}
CAP = margins.CAP


def sample(refs, views, raw, dual, extra, test, fixed):
    prior = twin.edit(refs, raw, dual, extra, test, "detail", fixed)
    return cross.sample(refs, views, prior, fixed)


def predict(prior, raw):
    """Fit a second chart with acquisition-specific noise and curvature averaging.

    The v15 context validates the input and supplies the visibility mask.
    Reproduce its same held centre and polarity constraints.
    """
    ids = np.flatnonzero(prior.allowed)
    output = np.zeros((len(raw), 2))
    if not len(ids):
        return output
    observations = cross_read.screen(raw[ids])
    sign = observations[..., 4]
    observations[(sign.min(2) < 0) & (sign.max(2) > 0)] = 0
    ends = observations[:, :, ::2, 3] > 0
    votes = np.stack([v.weight[ids] for v in prior.votes], axis=1)
    quality = 4 * ends.all(2) + 2 * ends.any(2) + votes
    primary = np.where(votes > 0, quality, -1).argmax(1)
    observations[np.arange(len(ids)), primary, 1] = 0
    output[ids] = np.column_stack(fusion_sites.predict(observations))
    return output


class Model:
    def __init__(self, refs, raw, dual, extra, test, fixed, samples, axes):
        self.refs = refs
        self.prior = twin.edit(refs, raw, dual, extra, test, "detail", fixed)
        self.edges, self.normal = frame(refs[0])
        self.anchor = dot(refs[-1].points - refs[0].points, self.normal)
        self.context = cross.context(self.prior, samples, axes)
        self.auxiliary = predict(self.prior, samples)
        pooled = agree(self.prior.votes)
        self.y = pooled.shift
        self.geometric = fusion_geometry.fit(
            self.edges, self.normal, refs[-1].points, self.prior.support, self.y, pooled.weight
        )
        w = np.stack([v.weight for v in self.prior.votes])
        d = np.stack([v.shift for v in self.prior.votes])
        _, _, unc, _, active = twin.readings(raw, dual, extra, fixed)
        variance = np.maximum(unc, (test[..., 4] - d) ** 2 + test[..., 5] ** 2)
        variance = np.where(active, variance, unc) + (d - self.y) ** 2
        self.v = (w * variance).sum(0) / np.maximum(w.sum(0), 1.0e-10)

    def edit(self, method, *, geometry=True, context=True):
        if method == "repeat":
            return cross.edit(self.refs, self.prior, self.context, "relay")
        if method == "twin":
            return self.prior
        rule = RULES[method]
        y = self.y
        sign = np.sign(y)
        z, scatter, count, lev, curvature = self.geometric.T
        if not geometry:
            z = y
            scatter = lev = curvature = np.zeros_like(y)
        # Local predictions use the same acquisitions and cannot count as
        # independent repetitions. Disagreement always increases the spread.
        height = z + rule.curvature * np.clip(curvature, -0.25, 0.25)
        center = rule.mix * height + (1 - rule.mix) * y
        spread = np.sqrt(
            0.033**2
            + self.v * rule.spread**2
            + (height - y) ** 2 * 0.21
            + scatter**2 * (lev + 0.18)
        )
        mu, sd, available, both, crossing = self.context.T
        trusted = (available > 0) & (sd < 0.36) & ((both + crossing) > 0) & context
        conflict = np.maximum(0, abs(center - mu) - sd)
        prediction, scale = self.auxiliary.T
        # Use the more skeptical of the two readers. Neither can request motion.
        conflict = np.maximum(conflict, np.maximum(0, abs(center - prediction) - 1.3 * scale))
        spread = np.hypot(spread, np.where(trusted, 0.5 * conflict, 0))
        target = np.clip(
            rule.slope * (sign * center - rule.penalty * spread),
            0,
            np.minimum.reduce((np.abs(y), np.abs(center), np.full_like(y, CAP))),
        )
        target = np.minimum(target, np.maximum(0, BOUND - 0.0005 - sign * self.anchor))
        support = self.prior.support & (count >= 6)
        allowed = support & (target > 0.004)
        goal = np.where(allowed, sign * target, 0)
        lo, hi = np.minimum(goal, 0), np.maximum(goal, 0)
        step = preserve(
            self.refs, self.refs[-1], obstacle(self.edges, lo, hi, goal)[:, None] * self.normal
        )
        return margins.Decision(
            step, allowed, self.prior.adjacent, lo, hi, self.prior.votes, support
        )
