"""Bounded transverse displacement of an exit prior. All lengths in physical mm."""

import numpy as np
from scipy.special import logsumexp


def frames(p):
    """Carry a normal frame along the path with minimal rotation."""
    t = np.gradient(p, axis=0)
    length = np.linalg.norm(t, axis=1)
    if np.any(length < 1e-7):
        raise ValueError("Undefined tangent")
    t /= length[:, None]
    u = np.eye(3)[abs(t[0]).argmin()]
    first = []
    for v in t:
        u = u - v * (v @ u)
        n = np.linalg.norm(u)
        if n < 1e-7:
            raise ValueError("Ambiguous frame")
        u = u / n
        first.append(u)
    return np.stack([first, np.cross(t, first)], axis=1)


def response(xyz, basis, sample):
    """Reject incomplete rings and isolated edges, using opposing radial pairs."""
    angle = np.arange(16) * np.pi / 8
    directions = np.stack([np.cos(angle), np.sin(angle)], axis=1) @ basis
    centre = sample(xyz)
    scores = []
    for radius in (1.45, 2.65):
        surround = sample(xyz[:, :, None, :] + radius * directions[:, None])
        delta = surround - centre[:, :, None]
        both = np.minimum(delta[..., :8], delta[..., 8:])
        robust = np.median(both, axis=-1)
        score = np.tanh(np.maximum(robust - 0.026, 0) * 5) * (both > 0.025).mean(-1)
        scores.append(np.where(np.isfinite(delta).all(-1), score, 0))
    return (scores[0] + scores[1]) * 0.5


def marginal(log_score, transition):
    """Exact log-domain sum-product for a finite chain of displacement states."""
    fwd = log_score.copy()
    bwd = np.zeros_like(fwd)
    for i in range(1, len(fwd)):
        fwd[i] += logsumexp(fwd[i - 1, :, None] + transition, axis=0)
    if not np.isfinite(fwd[-1]).any():
        raise ValueError("No feasible path")
    for i in range(len(fwd) - 2, -1, -1):
        bwd[i] = logsumexp(transition + (bwd[i + 1] + log_score[i + 1])[None, :], axis=1)
    log_p = fwd + bwd
    return np.exp(log_p - logsumexp(log_p, axis=1, keepdims=True))


def split_peaks(p, basis, sample, clear):
    """Search a wider disk for two dark basins separated by a bright saddle."""
    uv = np.indices((11, 11)).reshape(2, -1).T - 5
    uv = uv[(uv**2).sum(1) <= 25] * 0.45
    xyz = p[:, None] + uv @ basis
    v = sample(xyz)
    finite = np.isfinite(v)
    ok = (clear(xyz) >= 1.85) & finite
    v = np.where(ok, v, np.inf)
    best = v.argmin(1)
    anchor = xyz[np.arange(len(p)), best, None]
    saddle = sample((xyz + anchor) / 2)
    rivals = (np.linalg.norm(xyz - anchor, axis=2) >= 1.5) & (saddle > v + 0.055)
    split = rivals.any(1)
    # A merged pair may have only one minimum. A sudden switch of that minimum
    # between fully sampled neighbouring sections makes the whole edit unsafe.
    full = finite.all(1) & ok.any(1)
    step = np.linalg.norm(np.diff(uv[best], axis=0), axis=1)
    # A parallel distractor can persist along the entire trajectory without a
    # jump. Require compatibility with both fixed ends before moving the middle.
    anchored = full & (np.linalg.norm(uv[best], axis=1) <= 0.70)
    if (
        not anchored[:3].any()
        or not anchored[-3:].any()
        or np.any(full[1:] & full[:-1] & (step > 1.5))
    ):
        return np.ones(len(p), bool)
    split &= np.r_[False, split[:-1]] | np.r_[split[1:], False]
    # Sustained competition anywhere vetoes the whole curve edit.
    return np.full(len(p), split.any(), bool)


def refine(prior, sample, clear, *, guard=True):
    """Propose a curve only. Never treat estimates, spreads or scores as labels."""
    prior = np.asarray(prior, dtype=float)
    if prior.shape != (97, 3) or not np.isfinite(prior).all():
        raise ValueError("Expected a finite exit trajectory")
    ids = np.arange(0, 97, 4)
    p = prior[ids]
    basis = frames(p)
    uv = np.indices((7, 7)).reshape(2, -1).T - 3
    uv = uv[(uv**2).sum(1) <= 9] * 0.45
    sq = (uv**2).sum(1)
    target = p[:, None] + uv @ basis
    score = response(target, basis, sample)
    possible = clear(target) >= 1.85
    possible[[0, -1]] &= sq == 0
    if not possible.any(1).all():
        return prior.copy(), {"reason": "blocked"}
    split = split_peaks(p, basis, sample, clear) if guard else np.zeros(len(p), bool)
    score[split] = 0
    distance2 = ((uv[:, None] - uv[None, :]) ** 2).sum(-1)
    transition = -distance2 / (2 * 0.4**2)
    unary = 6.0 * score - sq / (2 * 0.97**2)
    prob = marginal(np.where(possible, unary, -np.inf), transition)
    mu = prob @ uv
    spread = np.sqrt(np.maximum(0, prob @ sq - (mu**2).sum(1)))
    peak = np.where(possible, score, 0).max(1)
    # Reject a barycentre between two distinct, comparably strong peaks.
    d = distance2[prob.argmax(1)]
    remote = np.where(possible & (d >= 1.2**2), score, 0).max(1)
    usable = (peak > (0.16 if guard else 0.08)) & (remote < 0.9 * peak) & (spread < 0.68)
    usable[[0, -1]] = False
    # Suppress isolated votes. No long splines or overshooting at missing stations.
    usable &= np.r_[False, usable[:-1]] | np.r_[usable[1:], False]
    shift = np.einsum("ni,nij->nj", mu * usable[:, None], basis)
    delta = np.stack([np.interp(np.arange(97), ids, dim) for dim in shift.T], axis=1)
    candidate = prior + delta
    ok = bool(np.all(clear(candidate) >= 1.85))
    return (candidate if ok else prior.copy()), {
        "reason": "proposed" if ok and usable.any() else ("no_peak" if ok else "clearance"),
        "stations": np.flatnonzero(usable).tolist(),
        "split": np.flatnonzero(split).tolist(),
        "spread": spread.tolist(),
    }


def matches(hits):
    """Conservative, nearest-first one-to-one plane matching across acquisitions."""
    valid = [h for h in hits if not h["oblique"] and h["contrast"] > 0.055 and h["brighter"] >= 10]
    edges = []
    for a in valid:
        if a["series"] != "t1":
            continue
        for b in valid:
            if b["series"] != "source":
                continue
            d = np.linalg.norm(np.subtract(a["xyz"], b["xyz"]))
            if d <= 1.85:
                edges.append((d, a["card"], b["card"], a["index"], b["index"]))
    chosen = []
    used = set()
    for _, a, b, i, j in sorted(edges):
        if a not in used and b not in used:
            chosen.append([a, b, i, j])
            used.update([a, b])
    return chosen
