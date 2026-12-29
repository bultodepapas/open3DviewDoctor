"""Rebuild the frozen mixed parent per input and evaluate only additional motion."""

import numpy as np
from benchmark_shell import acquisitions
from branch_trial import prepare
from branches import Pass
from compare_conditional import quadrature, worst
from conditional import path_margins
from elastic import BOUND
from mixed_noise import adaptive
from validate_mixed import NULL
from weak_surface import ARMS, CAP, Weak

from trasluz.mesh import TriangleMesh
from trasluz.mesh.distance import distance_to_surface

NEGATIVE = NULL + ("blank",)


def setup(origin, pairs):
    rank = prepare(origin, pairs)
    views = [adaptive(v) for v in acquisitions(pairs)]
    state = Pass(rank.references, views, rank.protected, rank.old)
    result = state.edit("revisit")
    parent = TriangleMesh(rank.before.points + result.step, rank.before.triangles)
    excluded = result.permitted | result.dual.any(0)
    return Weak((*rank.references, parent), views, rank.protected, excluded)


def measure(seed, case, module, origin, pairs, truth):
    model = setup(origin, pairs)
    baseline = model.before
    areas = np.repeat(np.linalg.norm(origin.area_vectors(), axis=1) / 3, 3)
    for method in ARMS:
        if method == "mixed":
            step = np.zeros_like(baseline.points)
            spread = 0.0
        else:
            proposal = model.edit(method)
            step = proposal.step
            if step[~proposal.allowed].any() or (proposal.allowed & model.blocked).any():
                raise ValueError("Changed lock")
            sd = proposal.spread[proposal.allowed]
            spread = float(sd.mean()) if len(sd) else 0.0
        after = TriangleMesh(baseline.points + step, baseline.triangles)
        move = np.linalg.norm(step, axis=1)
        peak = move.max()
        total = np.linalg.norm(after.points - origin.points, axis=1).max()
        margin = path_margins(model.refs, baseline, step).min()
        if not (peak <= CAP + 1e-9 and total <= BOUND and margin >= 0.60):
            raise ValueError("Unbounded motion")
        row = {
            "seed": seed,
            "case": case,
            "method": method,
            "peak": float(peak),
            "moved": float(np.mean(move > 1e-6)),
            "total": float(total),
            "margin": float(margin),
            "spread": spread,
        }
        if case in NEGATIVE:
            yield dict(row, mae="", tail="", harm="", reverse="")
            continue
        e = np.abs(module.distance(seed, quadrature(after)))
        if method == "mixed":
            initial = e
        yield dict(
            row,
            mae=float(np.average(e, weights=areas)),
            tail=worst(e, areas),
            harm=worst(np.maximum(0, e - initial), areas),
            reverse=float(distance_to_surface(truth, after).mean()),
        )
