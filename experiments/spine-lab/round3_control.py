"""Measure recovery from a known translation on simulated orthogonal mask views."""

import numpy as np
from retention import HELD_OUT, dice, load_mask, pieces, slices_last, thicken
from round3_agent import RECIPES
from scipy import ndimage as nd
from surface import iso

from trasluz.mesh.surface import TriangleMesh
from trasluz.mesh.voxelise import revoxelise


def benchmark(root, settings, mode):
    from round3_fit import anchors, deform

    shift = np.array([0.45, -0.4, 0.35])
    rng = np.random.default_rng(2026)
    rows = []
    for case in HELD_OUT[:3]:
        scan = load_mask(root, case, "t2_SPACE")
        for label, truth in pieces(slices_last(scan, int(np.abs(scan.direction[0]).argmax()))):
            smooth = nd.gaussian_filter(truth.data.astype("f"), 0.55 / np.array(truth.spacing))
            target = iso(smooth - 0.5, truth, np.zeros(3))
            geo = {"one": TriangleMesh(target.points + shift, target.triangles)}
            views = []
            for axis, weight in enumerate(
                [settings["axial_weight"], settings["cross_weight"], 1.0]
            ):
                vol = slices_last(truth.with_data(smooth), axis)
                step = round(4 / vol.spacing[2])
                partial = thicken(vol, step, axis % step)
                noisy = partial.data * (-1 if axis == 0 else 1) + rng.normal(
                    0, 0.035, partial.shape
                )
                views.append((str(axis), partial.with_data(noisy.astype("f")), np.eye(4), weight))
            constraints, _ = anchors(geo, views, settings)
            results = {"unchanged": geo["one"], "target": target}
            for tag, recipe in RECIPES.items():
                results[tag] = deform(geo, constraints, recipe, mode)[0]["one"]
            scores = {tag: dice(revoxelise(m, truth), truth.data) for tag, m in results.items()}
            rows.append({"case": case, "label": label, "scores": scores})
            print("simulated", case, label, scores, flush=True)
    return {
        "shift_mm": shift.tolist(),
        "pieces": rows,
        "mean": {k: float(np.mean([row["scores"][k] for row in rows])) for k in rows[0]["scores"]},
    }
