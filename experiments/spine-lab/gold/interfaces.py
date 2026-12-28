"""Check paired changes in the model at both disc caps, keeping face indices and weights fixed."""

import os
import sys
from pathlib import Path

import numpy as np
from decide_gold import decisions_for, frozen
from propose import frame, read_options
from reference import BONES, DISCS, document, put, sealed, surfaces

from trasluz.mesh.contact import self_crossings
from trasluz.mesh.distance import distance_to_surface


def caps(before, after, neighbours, updated=None):
    _, _, axis = frame(before)
    faces = before.triangles
    area = before.area_vectors()
    weights = np.linalg.norm(area, axis=1)
    if np.any(weights <= 0) or np.any((area * after.area_vectors()).sum(1) <= 0):
        raise ValueError("Degenerate or reversed triangle")
    result = {}
    for sign, name, bone in zip((1, -1), ("upper", "lower"), neighbours, strict=True):
        use = (area @ axis) * sign > 0.68 * weights
        if not np.any(use):
            raise ValueError("Missing interface")
        centres = [m.points[faces[use]].mean(1) for m in (before, after)]
        a = distance_to_surface(centres[0], bone)
        b = distance_to_surface(centres[1], bone if updated is None else updated[int(sign < 0)])

        def stats(d, selected=weights[use]):
            return float(np.average(d, weights=selected))

        result[name] = {
            "faces": int(use.sum()),
            "before_mm": stats(a),
            "after_mm": stats(b),
            "fraction_closer": stats(b < a),
            "fraction_within_1mm": stats(b <= 1),
        }
    return result


def inspect(out):
    info = frozen(out)
    models = read_options(out)
    choices = decisions_for(out)
    if choices != document(out / "decisions.json"):
        raise ValueError("Ballots did not reproduce the decision")
    original = models["original"]
    final = surfaces(out / "gold.npz")
    if original.keys() != final.keys():
        raise ValueError("Inventory changed")
    changed = []
    for k, m in final.items():
        expected = models[choices[k]["selected"]][k] if k in DISCS else original[k]
        if (
            not np.array_equal(m.triangles, original[k].triangles)
            or not np.array_equal(m.points, expected.points)
            or not np.array_equal(m.triangles, expected.triangles)
        ):
            raise ValueError("Topology or choice mismatch")
        if not np.array_equal(m.points, original[k].points):
            if len(self_crossings(m, tolerance_mm=1e-6)):
                raise ValueError("Self intersection")
            changed.append(k)
    if set(changed) != set(info["changed"]):
        raise ValueError("Unexpected edit")
    rows = {
        k: caps(original[k], final[k], (original[BONES[i]], original[BONES[i + 1]]))
        for i, k in enumerate(DISCS)
    }
    put(
        out / "interfaces.json",
        {
            "gold": sealed(out / "gold.json"),
            "method": "Original cap face centroids to closest adjacent bone triangle. Fixed original area weights. Absolute signed normal projection > 0.68.",
            "scope": "Mesh separation only. No identification of tissue, gap or anatomical thickness.",
            "parts": rows,
        },
    )


if __name__ == "__main__":
    os.umask(0o077)
    inspect(Path(sys.argv[1]))
