"""Predeclared paired tests of long profiles and branch association against the rank pass."""

import numpy as np
from benchmark_shell import acquisitions
from branches import ARMS, CAP, Pass
from compare_conditional import quadrature, worst
from conditional import Conditional, path_margins
from elastic import BOUND
from gray_fit import Trial
from guard_gray import Guarded, conservative

from trasluz.mesh import TriangleMesh
from trasluz.mesh.distance import distance_to_surface

NEGATIVE = ("noise", "shared", "independent", "ramp", "flat", "null", "empty")


def prepare(origin, pairs):
    views = list(acquisitions(pairs))
    prepared = [conservative(v) for v in views]
    fixed = np.zeros(len(origin.points), bool)
    first = Trial(origin, views, fixed).previous()
    d, allowed, votes = Guarded(origin, prepared, fixed).edit(first)
    mid = TriangleMesh(first.points + d, first.triangles)
    parent = Conditional(origin, first, mid, votes, allowed, prepared).propose("rank")
    before = TriangleMesh(mid.points + parent.step, mid.triangles)
    return Pass((origin, first, mid, before), [v for v, _ in prepared], fixed, parent.allowed)


def measure(seed, case, module, origin, pairs, truth):
    model = prepare(origin, pairs)
    before = model.before
    weight = np.repeat(np.linalg.norm(origin.area_vectors(), axis=1) / 3, 3)
    for m in ARMS:
        proposal = model.edit(m) if m != "rank" else None
        step = proposal.step if proposal else np.zeros_like(before.points)
        if proposal and step[~proposal.permitted].any():
            raise ValueError("Moved blocked vertex")
        candidate = TriangleMesh(before.points + step, before.triangles)
        move = np.linalg.norm(step, axis=1)
        total = np.linalg.norm(candidate.points - origin.points, axis=1)
        ratio = path_margins(model.references, before, step)
        if not (np.all(ratio >= 0.6) and np.all(total <= BOUND) and np.all(move <= CAP + 1e-9)):
            raise ValueError("Invalid proposal")
        row = {
            "seed": seed,
            "case": case,
            "method": m,
            "moved": float(np.mean(move > 1e-6)),
            "new": float(np.mean((move > 1e-6) & ~model.old)),
            "peak": float(move.max()),
            "total": float(total.max()),
            "margin": float(ratio.min()),
        }
        if case in NEGATIVE:
            yield dict(row, mae="", p95="", harm="", tail="", reverse="")
            continue
        err = np.abs(module.distance(seed, quadrature(candidate)))
        if m == "rank":
            ref = err
        order = np.argsort(err)
        p95 = err[order[np.searchsorted(np.cumsum(weight[order]), 0.95 * weight.sum())]]
        yield dict(
            row,
            mae=float(np.average(err, weights=weight)),
            p95=float(p95),
            harm=worst(np.maximum(err - ref, 0), weight),
            tail=worst(err, weight),
            reverse=float(np.mean(distance_to_surface(truth, candidate))),
        )
