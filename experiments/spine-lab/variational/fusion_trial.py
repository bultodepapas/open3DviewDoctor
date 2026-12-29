"""Compare conditioned contour updates on common frozen synthetic parents."""

import fusion
import fusion_parent
import fusion_phantom
import margins
import numpy as np
from compare_conditional import quadrature, worst
from conditional import path_margins
from elastic import BOUND
from margin_score import score

from trasluz.mesh import TriangleMesh
from trasluz.mesh.distance import distance_to_surface


def scenes(cache, seed, held):
    yield from fusion_parent.load(cache, seed)
    if held:
        from benchmark_shell import shape
        from reverse_check import boundary

        origin = shape(*fusion_phantom.label_map(seed))
        truth = boundary(lambda x: fusion_phantom.distance(seed, x))
        for c, pairs in fusion_phantom.scenarios(seed).items():
            yield (
                fusion_phantom,
                c,
                truth,
                *fusion_parent.complete(*fusion_parent.fresh(origin, pairs)),
            )


def evaluate(cache, seed, arms, controls, held=False):
    if held:
        from section_target import prepare
    for module, c, truth, refs, views, fixed, raw, dual, extra, test in scenes(cache, seed, held):
        origin, before = refs[0], refs[-1]
        model = fusion.Model(
            refs,
            raw,
            dual,
            extra,
            test,
            fixed,
            *fusion.sample(refs, views, raw, dual, extra, test, fixed),
        )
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
            if m == "fifteen":
                step = np.zeros_like(before.points)
            else:
                edit = model.edit(arms[-1] if m == "ablation" else m, geometry=m != "ablation")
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
