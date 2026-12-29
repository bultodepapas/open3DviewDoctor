"""Reconstruct 12 on analytic volumes, then compare fresh readings from the same endpoint."""

import companion
import margins
import numpy as np
from benchmark_shell import shape
from compare_conditional import quadrature, worst
from conditional import path_margins
from elastic import BOUND
from margin_score import score
from margin_trial import baseline, inputs
from reverse_check import boundary

from trasluz.mesh import TriangleMesh
from trasluz.mesh.distance import distance_to_surface


def scenes(seed, held):
    yield from inputs(seed, held=True)
    if held:
        import offset_scenes

        origin = shape(*offset_scenes.label_map(seed))
        truth = boundary(lambda x: offset_scenes.distance(seed, x))
        for key, pairs in offset_scenes.scenarios(seed).items():
            yield offset_scenes, key, truth, origin, pairs


def evaluate(seed, arms, controls, held=False):
    if held:
        from section_target import prepare
    for module, c, truth, origin, pairs in scenes(seed, held):
        old, views, fixed, _, _ = baseline(origin, pairs)
        first, mask = margins.sample(old, views, fixed)
        parent = margins.edit(old, first, "shrink", fixed, mask)
        before = TriangleMesh(old[-1].points + parent.step, origin.triangles)
        refs = (*old, before)
        raw, dual, extra = companion.sample(refs, views, fixed)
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
            if m == "twelve":
                step = np.zeros_like(before.points)
            else:
                if m == "repeat":
                    edit = margins.edit(refs, raw, "shrink", fixed, dual)
                else:
                    edit = companion.edit(
                        refs,
                        raw,
                        dual,
                        extra,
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
