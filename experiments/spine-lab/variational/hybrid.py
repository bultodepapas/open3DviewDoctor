"""Version 17. Fall back to a bounded native pass only on unsupported patches."""

import fusion
import margins
import numpy as np
from conditional import preserve
from scipy.sparse.csgraph import connected_components
from unanimous import obstacle

RULES = {"patchwise": 0.5}
CAP = fusion.CAP


def fallback(edges, support, fitted):
    """Do not override the uncertainty veto on any geometrically estimable patch."""
    use = np.zeros_like(support)
    if support.any():
        _, labels = connected_components(edges[support][:, support], directed=False)
        geometric = np.bincount(labels, weights=fitted[support]) > 0
        use[support] = ~geometric[labels]
    return use


def edit(model, rule):
    strict = model.edit("sharp")
    old = model.edit("repeat")
    missing = fallback(model.edges, model.prior.support, strict.support)
    # Reuse the v15 allowance only if there is no estimable quadratic anywhere
    # on the component. Where a chart exists, require that its new reader
    # does not favor the other direction beyond its own spread.
    mu, sd = model.auxiliary.T
    _, unc, available, both, crossing = model.context.T
    trusted = (available > 0) & (unc < 0.36) & ((both + crossing) > 0)
    request = old.upper + old.lower
    conflict = trusted & (np.sign(request) * mu < -1.3 * sd)
    take = missing & old.allowed & ~conflict
    goal = np.where(take, RULES[rule] * request, strict.lower + strict.upper)
    lo, hi = np.minimum(goal, 0), np.maximum(goal, 0)
    support = strict.support | missing
    allowed = strict.allowed | take
    step = preserve(
        model.refs, model.refs[-1], obstacle(model.edges, lo, hi, goal)[:, None] * model.normal
    )
    decision = margins.Decision(step, allowed, strict.adjacent, lo, hi, strict.votes, support)
    margins.verify(model.refs, decision, step)
    if np.any(allowed & ~model.prior.support) or np.any(take & strict.support):
        raise ValueError("Fallback crossed a lock or a fitted patch")
    return decision
