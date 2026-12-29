"""Reconstruct the two frozen comparators from public, analytic signals."""

import compare_branches
import edge_cases
import gray_phantom
import numpy as np
import probe_cases
import unanimous
import weak_cases
from benchmark_shell import acquisitions, shape
from branch_trial import prepare
from branches import Pass
from mixed_noise import adaptive
from reverse_check import boundary
from stress_gray import controls
from validate_mixed import drift
from weak_surface import Weak

from trasluz.mesh import TriangleMesh


def rebuild(origin, pairs):
    rank = prepare(origin, pairs)
    views = [adaptive(v) for v in acquisitions(pairs)]
    parent = Pass(rank.references, views, rank.protected, rank.old).edit("revisit")
    eight = TriangleMesh(rank.before.points + parent.step, origin.triangles)
    refs = (*rank.references, eight)
    secondary = Weak(refs, views, rank.protected, parent.permitted | parent.dual.any(0)).edit(
        "stable"
    )
    end = unanimous.correct(refs, parent.votes, parent.permitted, rank.protected)
    use, delta = unanimous.combine(refs, end, secondary.allowed, secondary.step)
    ten = TriangleMesh(eight.points + delta, origin.triangles)
    strong = np.stack([(v.shift, v.weight) for v in parent.votes])
    local = np.stack([(v.vote.shift, v.vote.weight) for v in secondary.estimates])
    votes = np.where(secondary.allowed[None, None], local, strong)
    return (*refs, ten), votes, end.allowed | use, use, rank.protected


def scenes(seed, held=False):
    modules = (gray_phantom, probe_cases, edge_cases, weak_cases)
    if held:
        import tilt_cases

        modules += (tilt_cases,)
    for module in modules:
        origin = shape(*module.label_map(seed))
        truth = boundary(lambda x, seed=seed, m=module: m.distance(seed, x))
        cases = module.scenarios(seed)
        if module is gray_phantom:
            cases.update(controls(seed))
            cases["drift"] = drift(seed, cases["clean"])
            reflected, pairs = compare_branches.mirrored(seed, cases["clean"])
            yield module, "mirror", truth, shape(*reflected), pairs
        for c, pairs in cases.items():
            yield module, c, truth, origin, pairs
