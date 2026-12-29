"""Conditional refinement of a frozen A3 mesh. No new vertices are unlocked."""

from dataclasses import dataclass
from types import SimpleNamespace

import bayes_gray
import elastic
import numpy as np
import robust_shell
from scipy.sparse.csgraph import connected_components

from trasluz.mesh import TriangleMesh

CAP = 0.22
METHODS = ("A3", "huber", "conditioned", "rank", "rank-short")


def dot(a, b):
    return np.einsum("ij,ij->i", a, b)


def minimum(q0, qhalf, q1):
    """Exact interval minimum of a quadratic interpolating three prescribed values."""
    a = 2 * (q0 + q1 - 2 * qhalf)
    b = q1 - q0 - a
    interior = (a > 0) & (b < 0) & (b > -2 * a)
    drop = np.divide(b * b, 4 * a, out=np.zeros_like(a, dtype=float), where=interior)
    return np.minimum(q0 - drop, q1)


def path_margins(references, before, step):
    """Each oriented projected area must retain 60% of its starting value."""
    base = before.area_vectors()
    mid, end = (
        TriangleMesh(before.points + t * step, before.triangles).area_vectors() for t in (0.5, 1)
    )
    if not np.isfinite(mid).all() or not np.isfinite(end).all():
        raise ValueError("Invalid path")
    margins = []
    for ref in references:
        if not np.array_equal(ref.triangles, before.triangles):
            raise ValueError("Incompatible topology")
        v = ref.area_vectors()
        q0 = dot(v, base)
        if not np.all(q0 > 0):
            raise ValueError("Parent orientation mismatch")
        margins.append(minimum(q0, dot(v, mid), dot(v, end)) / q0)
    return np.minimum.reduce(margins)


def preserve(references, before, delta):
    step = delta.copy()
    for _ in range(32):
        step = elastic.preserve_faces(before, step)
        bad = path_margins(references, before, step) < 0.61
        if not bad.any():
            return step
        step[np.unique(before.triangles[bad])] *= 0.5
    raise ValueError("Could not bound projected area")


def strength(votes):
    evidence = elastic.agree(votes)
    scatter = sum(v.weight * (v.shift - evidence.shift) ** 2 for v in votes)
    variance = scatter / np.maximum(evidence.weight, 1e-12)
    return evidence.weight * np.exp(-variance / (2 * 0.2**2))


def off_surface(origin, normals, prepared):
    """Synchronous matched negative controls. Keep view correlations intact."""
    # Sample a systematic subset of mesh indices without looking at intensities.
    ids = np.linspace(0, len(normals) - 1, min(512, len(normals)), dtype=int)
    n = normals[ids]
    points = np.concatenate([origin.points[ids] + t * n for t in (-6, 6)])
    n = np.tile(n, (2, 1))
    plane = SimpleNamespace(points=points)
    scores = []
    cover = np.zeros(len(n), dtype=int)
    for view, pool in prepared:
        # Restrict controls to points with two geometrically testable transects.
        # Use the same interpolation geometry for the dummy coverage test.
        def valid(profiles, sigma, scale, noise, *, wide=False):
            return elastic.Evidence(np.zeros(len(profiles)), np.ones(len(profiles)))

        cover += elastic.observe(view, points, n, matcher=valid).weight > 0
        scores += elastic.observations(
            plane, n, [view], np.zeros(len(n), bool), bayes_gray.match, pool=pool
        )
    return strength(scores)[cover >= 2]


def tail_probability(samples, measured):
    """Empirical competition rank, including ties. Not a calibrated p-value."""
    if not np.isfinite(samples).all() or not np.isfinite(measured).all():
        raise ValueError("Non-finite control")
    return 1 - np.searchsorted(np.sort(samples), measured, side="left") / (1 + len(samples))


def supported_components(edges, mask):
    """Suppress isolated votes and small connected islands of coincidence."""
    result = np.zeros_like(mask)
    if mask.any():
        _, labels = connected_components(edges[mask][:, mask], directed=False)
        result[mask] = np.bincount(labels)[labels] >= 6
    return result


def fit(edges, votes, allowed, parent, rank, cap):
    """Box-constrained Huber data terms, membrane and proximity to the actual parent.

    Use simultaneous projected updates preconditioned by the diagonal upper
    curvature. Per-view influence saturates at 0.20. The parent and boundary
    terms are strictly positive, including on an isolated free component.
    """
    result = parent.copy()
    if not allowed.any():
        return result
    active = np.flatnonzero(allowed)
    shift, weights = (np.stack([getattr(v, k)[active] for v in votes]) for k in ("shift", "weight"))
    risk = rank[active]
    weights *= (1 - risk) ** 2
    anchor = parent[active]
    lo = np.maximum(-elastic.BOUND + 0.0005, anchor - cap)
    hi = np.minimum(elastic.BOUND - 0.0005, anchor + cap)
    if np.any(lo > hi):
        raise ValueError("Incompatible offset limits")
    # Coupling is symmetric on the free set. Known neighbours contribute
    # explicit Dirichlet data instead of a fictitious offset of zero.
    coupling = 0.33 * edges[active][:, active]
    rim = 0.075 * edges[active][:, ~allowed]
    prior = 0.095 + 0.85 * risk
    diagonal = prior + coupling.sum(axis=1).A1 + rim.sum(axis=1).A1
    rhs = prior * anchor + rim @ parent[~allowed]
    curvature = diagonal + weights.sum(0)
    x = np.clip(anchor, lo, hi)
    # For the unprojected step the Jacobian has nonnegative entries, with
    # max row sum <= 1 - min(prior / curvature). Clamping is nonexpansive.
    contract_gap = np.min(prior / curvature)
    for _ in range(1 + int(np.ceil(np.log(2e8) / contract_gap))):
        force = (weights * np.clip(shift - x, -0.20, 0.20)).sum(0)
        y = np.clip(x + (rhs + coupling @ x - diagonal * x + force) / curvature, lo, hi)
        if np.max(np.abs(y - x)) <= 1e-7 * contract_gap:
            result[active] = y
            return result
        x = y
    raise ValueError("Conditional fit did not converge")


@dataclass
class Proposal:
    step: np.ndarray
    allowed: np.ndarray
    rank: np.ndarray
    controls: np.ndarray


class Conditional:
    def __init__(self, origin, first, before, votes, allowed, prepared):
        self.origin, self.first, self.before = origin, first, before
        self.edges, self.normal = elastic.frame(origin)
        self.votes, self.allowed = votes, allowed
        self.parent = dot(before.points - origin.points, self.normal)
        self.controls = (
            off_surface(origin, self.normal, prepared) if allowed.any() else np.array([])
        )
        self.rank = tail_probability(self.controls, strength(votes))

    def propose(self, method):
        if method not in METHODS:
            raise ValueError("Unknown method")
        before = self.before
        step = np.zeros_like(before.points)
        use = self.allowed.copy()
        if method == "A3":
            return Proposal(step, np.zeros_like(use), self.rank, self.controls)
        cap = 0.12 if method == "rank-short" else CAP
        rank = np.zeros_like(self.rank)
        if method.startswith("rank"):
            rank = self.rank
            use = supported_components(self.edges, use & (rank <= 0.15))
        if method == "huber":
            u = robust_shell.solve(self.edges, elastic.agree(self.votes), use)
        else:
            u = fit(self.edges, self.votes, use, self.parent, rank, cap)
        # Keep the full float32-exported parent residual. An edit is normal
        # only, even near the last representable values of a locked vertex.
        du = np.clip(u - self.parent, -cap, cap)
        step[use] = du[use, None] * self.normal[use]
        step = preserve((self.origin, self.first, before), before, step)
        return Proposal(step, use, self.rank, self.controls)
