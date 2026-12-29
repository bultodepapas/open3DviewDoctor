"""Compare a paired-step veto and graph refinement with two frozen alternatives."""

import companion
import margins
import numpy as np
import twin
import twin_parent
from compare_conditional import quadrature, worst
from conditional import path_margins
from elastic import BOUND
from margin_score import score

from trasluz.mesh import TriangleMesh
from trasluz.mesh.distance import distance_to_surface


def evaluate(cache, seed, arms, controls, held=False):
    if held:
        from section_target import prepare
    for module, c, truth, refs, views, fixed, raw, dual, extra in twin_parent.load(cache, seed):
        origin, before = refs[0], refs[-1]
        test = twin.inspect_sites(refs, views, fixed, raw, dual, extra)
        images = [v.image for v in views]
        area = np.repeat(np.linalg.norm(origin.area_vectors(), axis=1) / 3, 3)

        def field(x, mod=module):
            return mod.distance(seed, x)

        def measure(
            mesh, start=None, field=field, area=area, images=images, truth=truth, target=None
        ):
            err = np.abs(field(quadrature(mesh)))
            return err, {
                "plane": score(mesh, images, field),
                "mae": float(np.average(err, weights=area)),
                "reverse": float(distance_to_surface(truth, mesh).mean()),
                "tail": worst(err, area),
                "harm": 0.0 if start is None else worst(np.maximum(err - start, 0), area),
                "coverage": target.score(mesh) if target is not None else "",
            }

        if c not in controls:
            target = prepare(images, field) if held else None
            start, initial = measure(before, target=target)
        for m in arms:
            if m == "thirteen":
                step = np.zeros_like(before.points)
            else:
                if m == "repeat":
                    edit = companion.edit(refs, raw, dual, extra, "smooth", fixed)
                else:
                    edit = twin.edit(
                        refs,
                        raw,
                        dual,
                        extra,
                        test,
                        arms[-1] if m == "ablation" else m,
                        fixed,
                        guard=m != "ablation",
                    )
                step = edit.step
                margins.verify(refs, edit, step)
            mesh = TriangleMesh(before.points + step, origin.triangles)
            margin = path_margins(refs, before, step).min()
            move = np.linalg.norm(step, axis=1)
            if not margin >= 0.6 or not np.all(
                np.linalg.norm(mesh.points - origin.points, axis=1) <= BOUND
            ):
                raise ValueError("Unbounded change")
            row = {
                "seed": seed,
                "case": c,
                "method": m,
                "peak": float(move.max()),
                "moved": float(np.mean(move > 1e-6)),
                "margin": float(margin),
            }
            if c in controls:
                values = dict.fromkeys(("plane", "mae", "reverse", "tail", "harm", "coverage"), "")
            elif not move.any():
                values = initial
            else:
                values = measure(mesh, start, target=target)[1]
            yield {**row, **values}
