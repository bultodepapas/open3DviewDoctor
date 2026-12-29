"""Version 18. Shrink the measured interval continuously when geometry is uncertain."""

import fusion
import margins
import numpy as np
from conditional import preserve
from unanimous import obstacle

RULES = {"shrinkage": 0.0625}
CAP = fusion.CAP


def edit(model, rule):
    strict = model.edit("sharp")
    direct = model.edit("repeat")
    request = direct.lower + direct.upper
    direction = np.sign(request)
    z, scatter, count, leverage, _ = model.geometric.T
    mu, sd = model.auxiliary.T
    _, unc, available, both, crossing = model.context.T
    trusted = (available > 0) & (unc < 0.36) & ((both + crossing) > 0)
    # Lack of an estimate is neutral. Count only adverse residuals. Never
    # narrow the spread by treating the two predictors as independent votes.
    scale = np.sqrt(0.05**2 + model.v + scatter**2 * (1 + leverage))
    opposition = np.where(count >= 6, np.maximum(0, -direction * z) / scale, 0)
    transverse = np.where(trusted, np.maximum(0, -direction * mu) / np.maximum(sd, 0.035), 0)
    conflict = np.maximum(opposition, transverse)
    fraction = RULES[rule] / (1 + conflict**2)
    # Where geometric support is strong, keep the exact version 16 interval.
    # Else retain only a fraction of a fully admitted version 15 request.
    weak = ~strict.allowed & direct.allowed & (conflict < 1.3)
    goal = np.where(weak, request * fraction, strict.lower + strict.upper)
    lo, hi = np.minimum(goal, 0), np.maximum(goal, 0)
    allowed = strict.allowed | weak
    step = preserve(
        model.refs, model.refs[-1], obstacle(model.edges, lo, hi, goal)[:, None] * model.normal
    )
    result = margins.Decision(
        step, allowed, strict.adjacent, lo, hi, strict.votes, strict.support | weak
    )
    margins.verify(model.refs, result, step)
    if np.any(allowed & ~model.prior.support) or np.any(
        abs(goal[weak]) > RULES[rule] * abs(request[weak])
    ):
        raise ValueError("Unauthorized movement")
    return result
