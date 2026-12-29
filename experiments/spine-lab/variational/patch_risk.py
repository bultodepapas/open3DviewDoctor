"""Estimate an offset from neighbouring votes while withholding the centre."""

from dataclasses import dataclass

import numpy as np
from conditional import dot, preserve
from elastic import BOUND, Evidence, agree, frame
from scipy.sparse import csr_matrix, diags
from unanimous import interval, obstacle

CAP = 0.16
ARMS = ("ten", "repeat", "nearby", "balanced", "strict", "cautious", "robust", "limited", "shield")
PENALTY = {"nearby": 0.0, "balanced": 0.52, "strict": 0.90}
RULES = {
    "cautious": (0.30, 1.50, 0.04),
    "robust": (0.40, 2.0, 0.035),
    "limited": (0.32, 2.6, 0.02),
    "shield": (0.55, 2.5, 0.03),
}


def adjacency(edges, normals, free, weak):
    i, j = edges.nonzero()
    cos = dot(normals[i], normals[j])
    keep = free[i] & free[j] & (weak[i] == weak[j]) & (cos > 0.8)
    # Use a symmetric subgraph. The original edge weights include length.
    i, j = i[keep], j[keep]
    g = csr_matrix((np.exp(-5 * (1 - cos[keep])), (i, j)), shape=edges.shape)
    return g.multiply(edges).tocsr()


def leave_out(edges, signal):
    """Conditional first and second moments with direct self-contribution removed."""
    degree = edges.sum(1).A1
    p = diags(0.72 / np.maximum(1e-12, degree)) @ edges + diags(np.where(degree > 0, 0.28, 1.0))
    square = p @ p
    fourth = square @ square
    values = []
    for half in (p, fourth):
        self_weight = half.multiply(half.T).sum(1).A1
        raw = half @ (half @ signal) - self_weight[:, None] * signal
        values.append(raw)
    return tuple(values)


@dataclass
class Decision:
    step: np.ndarray
    allowed: np.ndarray
    lower: np.ndarray
    upper: np.ndarray
    direct: np.ndarray
    rollback: np.ndarray


class Patch:
    def __init__(self, refs, raw, admitted, weak, blocked):
        self.refs = refs
        origin = refs[0]
        n = len(origin.points)
        if (
            raw.ndim != 3
            or raw.shape[1:] != (2, n)
            or len(raw) < 2
            or not np.isfinite(raw).all()
            or any(v.dtype != np.bool_ or v.shape != (n,) for v in (admitted, weak, blocked))
            or np.any(weak & ~admitted)
        ):
            raise ValueError("Invalid profile inputs")
        edges, self.normal = frame(origin)
        self.start = dot(refs[-2].points - origin.points, self.normal)
        self.current = dot(refs[-1].points - origin.points, self.normal)
        self.weak = weak
        votes = [Evidence(*v) for v in raw]
        pooled = agree(votes)
        self.free = admitted & ~blocked & (pooled.weight > 0)
        self.lo, self.hi = interval(votes, self.current)
        # Keep the same Dirichlet penalty on the rim. Do not couple two
        # free sites across a crease or across the weak/strong partition.
        i, j = edges.nonzero()
        keep = ~(self.free[i] & self.free[j]) | (
            (weak[i] == weak[j]) & (dot(self.normal[i], self.normal[j]) > 0.8)
        )
        self.edges = edges.multiply(
            csr_matrix((keep.astype(float), (i, j)), shape=edges.shape)
        ).tocsr()
        self.edges.eliminate_zeros()
        self.adj = adjacency(edges, self.normal, self.free, weak)
        w = pooled.weight * self.free
        y = pooled.shift
        var = sum(v.weight * (v.shift - y) ** 2 for v in votes) / np.maximum(1e-10, pooled.weight)
        signal = np.column_stack((w, w * y, w * (var + y**2)))
        estimates = leave_out(self.adj, signal)
        short, long = (t[:, 1] / np.maximum(t[:, 0], 1e-10) for t in estimates)
        spread = np.sqrt(
            np.maximum(estimates[1][:, 2] / np.maximum(estimates[1][:, 0], 1e-10) - long**2, 0)
        )
        self.support = (self.adj.getnnz(axis=1) >= 2) & (estimates[1][:, 0] > 0.12)
        self.center = 0.7 * long + 0.3 * short
        self.scatter = np.sqrt(var + spread**2 + (long - short) ** 2)

    def edit(self, method):
        if method not in ARMS[1:]:
            raise ValueError("Unknown patch method")
        lo, hi = self.lo, self.hi
        original = self.current - self.start
        if method == "repeat":
            move = lo + hi
        else:
            if method in RULES:
                weak, strong, retreat_cap = RULES[method]
                shrink = np.where(self.weak, weak, strong) * self.scatter
            else:
                retreat_cap = CAP
                shrink = PENALTY[method] * self.scatter
            trend = self.center - self.start
            predicted = np.sign(trend) * np.maximum(np.abs(trend) - shrink, 0)
            fresh = predicted - original
            # Advancing toward a boundary always requires unanimous central votes.
            move = np.clip(fresh, lo, hi)
            # A weak update may retreat towards 08 when the neighbourhood disagrees.
            retreat = np.clip(fresh, np.minimum(-original, 0), np.maximum(-original, 0))
            retreat = np.clip(retreat, -retreat_cap, retreat_cap)
            move = np.where(self.weak & (retreat != 0), retreat, move)
            move = np.where(self.support, move, 0)
        move = np.where(self.free, np.clip(move, -CAP, CAP), 0)
        move = np.where(np.abs(move) > 0.002, move, 0)
        move = np.clip(
            move,
            np.minimum(0, -BOUND + 0.0005 - self.current),
            np.maximum(0, BOUND - 0.0005 - self.current),
        )
        low = np.minimum(move, 0)
        high = np.maximum(move, 0)
        allowed = move != 0
        rollback = allowed & self.weak & (move * original < 0) & (method != "repeat")
        direct = allowed & ~rollback
        update = obstacle(self.edges, low, high, move)
        step = preserve(self.refs, self.refs[-1], update[:, None] * self.normal)
        return Decision(step, allowed, low, high, direct, rollback)


def verify(state, decision, delta, tol=1e-9):
    """Check before and after rounding, independently of the optimizer."""
    dx = dot(delta, state.normal)
    old = state.current - state.start
    if (
        not np.isfinite(delta).all()
        or np.any(delta[~decision.allowed])
        or np.any(decision.allowed & ~state.free)
        or np.any(np.linalg.norm(delta - dx[:, None] * state.normal, axis=1) > tol)
        or np.any(dx < decision.lower - tol)
        or np.any(dx > decision.upper + tol)
        or np.any(np.abs(dx) > CAP + tol)
        or np.any(decision.direct & ((dx < state.lo - tol) | (dx > state.hi + tol)))
        or np.any(
            decision.rollback
            & (~state.weak | (dx < np.minimum(-old, 0) - tol) | (dx > np.maximum(-old, 0) + tol))
        )
    ):
        raise ValueError("Invalid bounded patch edit")
