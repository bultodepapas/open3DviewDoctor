"""Conservative anisotropic shell fit for the existing partial spinal cord."""

from dataclasses import dataclass
from itertools import combinations, permutations, product

import elastic
import numpy as np
from scipy.sparse.csgraph import connected_components

from trasluz.mesh import TriangleMesh

BOUND = 0.35  # Physical edit budget in mm, not an estimate of precision.
END_BAND = 3.0


@dataclass(frozen=True)
class Proposal:
    motion: np.ndarray
    allowed: np.ndarray
    locked: np.ndarray
    votes: np.ndarray
    test_votes: np.ndarray
    registration_veto: bool


def longitudinal(mesh, edges):
    """Use the long direction of each connected surface only for regularization.

    Lock short or ambiguous components. Never infer which end is which.
    """
    count, labels = connected_components(edges, directed=False)
    area = np.bincount(
        mesh.triangles.ravel(),
        np.repeat(np.linalg.norm(mesh.area_vectors(), axis=1), 3),
        minlength=len(mesh.points),
    )
    locked = np.ones(len(mesh.points), bool)
    axes = np.zeros((count, 3))
    for component in range(count):
        ids = labels == component
        xyz = mesh.points[ids]
        weights = area[ids]
        if len(xyz) < 4 or not weights.sum():
            continue
        p = xyz - np.average(xyz, axis=0, weights=weights)
        values, vectors = np.linalg.eigh((p.T * weights) @ p)
        if values[2] <= 1.5 * values[1]:
            continue
        axis = axes[component] = vectors[:, 2]
        z = p @ axis
        locked[ids] = np.minimum(z - z.min(), z.max() - z) <= END_BAND
    weighted = edges.tocoo(copy=True)
    a, b = weighted.row, weighted.col
    delta = mesh.points[a] - mesh.points[b]
    projection = np.sum(delta * axes[labels[a]], axis=1)
    length2 = np.sum(delta**2, axis=1)
    weighted.data *= 1 + 1.5 * projection**2 / np.maximum(length2, 1e-12)
    return weighted.tocsr(), locked


def agreement(votes, checks):
    """The nearest agreeing step bounds travel. Review series can only reduce it."""
    evidence = elastic.agree(votes)
    signed = np.sign(evidence.shift)

    def distance(rows):
        return np.min([np.where(v.weight > 0, signed * v.shift, np.inf) for v in rows], axis=0)

    cap = np.minimum(BOUND - 0.001, distance(votes))
    if checks:
        cap = np.minimum(cap, distance(checks))
    cap = np.where(evidence.weight > 0, np.maximum(cap, 0), 0)
    return evidence, signed, cap


def translation_like(vote, normal):
    """A common image displacement is not evidence for local changes of shape."""
    valid = vote.weight > 0
    if valid.sum() < 24:
        return False
    w = np.sqrt(vote.weight[valid])
    a = normal[valid] * w[:, None]
    b = vote.shift[valid] * w
    if not np.any(b):
        return False
    offset = np.linalg.lstsq(a, b, rcond=1e-4)[0]
    residual = a @ offset - b
    return bool(residual @ residual < 0.30 * (b @ b))


def repeated(a, b):
    """Flag a reindexed copy, including an affine change of intensity scale.

    Only a rejection test. Distinct inputs still require trusted acquisition receipts.
    """
    if sorted(a.shape) != sorted(b.shape):
        return False
    lo, hi = float(a.min()), float(a.max())
    low, high = float(b.min()), float(b.max())
    if hi == lo or high == low:
        return hi == lo and high == low
    ratio = (high - low) / (hi - lo)
    sample = tuple(slice(None, None, max(n // 10, 1)) for n in a.shape)

    def matches(x, y, slope, start):
        predicted = start + slope * (x.astype(float) - lo)
        return np.allclose(predicted, y, rtol=0, atol=2e-6 * (high - low))

    for axes in permutations(range(3)):
        other = b.transpose(axes)
        if other.shape != a.shape:
            continue
        for signs in product((1, -1), repeat=3):
            candidate = other[tuple(slice(None, None, s) for s in signs)]
            for slope, start in ((ratio, low), (-ratio, high)):
                if matches(a[sample], candidate[sample], slope, start) and matches(
                    a, candidate, slope, start
                ):
                    return True
    return False


def fit(mesh: TriangleMesh, views, protected, checks=()):
    """Bound normal updates to connected patches of mutually supported vertices."""
    if len(views) < 2 or protected.dtype != bool or protected.shape != (len(mesh.points),):
        raise ValueError("Expected two fit acquisitions and a vertex lock mask")
    if any(
        repeated(a.image.data, b.image.data)
        for a, b in combinations(views, 2)
        if a.scale > 0 and b.scale > 0
    ):
        raise ValueError("Repeated fit acquisition")
    edges, normal = elastic.frame(mesh)
    weighted, ends = longitudinal(mesh, edges)
    locked = protected | ends

    def observe(slabs):
        return [elastic.observe(s, mesh.points, normal) for s in slabs]

    votes, review = observe(views), observe(checks)
    evidence, sign, cap = agreement(votes, review)
    veto = any(translation_like(v, normal) for v in votes + review)
    if veto:
        cap[:] = 0
    # A single search bin is too close to zero to resolve a movement.
    step = float(elastic.CENTRES[1] - elastic.CENTRES[0])
    active = (cap > 1.5 * step) & ~locked
    # Require one whole incident triangle with matching direction.
    allowed = np.zeros_like(active)
    for direction in (-1, 1):
        mask = active & (sign == direction)
        supported = mask[mesh.triangles].all(axis=1)
        allowed[mesh.triangles[supported]] = True
    scalar = elastic.solve(weighted, evidence, allowed)
    scalar = sign * np.clip(sign * scalar, 0, cap)
    motion = elastic.preserve_faces(mesh, normal * scalar[:, None])
    if np.any(motion[~allowed]) or not np.isfinite(motion).all():
        raise ValueError("Invalid shell proposal")

    def pack(rows):
        return np.asarray([[v.shift, v.weight] for v in rows]).reshape(len(rows), 2, len(normal))

    return Proposal(motion, allowed, locked, pack(votes), pack(review), veto)
