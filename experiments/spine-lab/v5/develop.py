"""Select on development contrasts, before opening the axial T2 or STIR volumes."""

import json
import sys
from pathlib import Path

import numpy as np
from fit import dump, geometry, group, load_nifti, read, verify_sidecar, write_sidecar
from refine import registered
from round3_linecheck import MODELS
from round3_linecheck import evaluate as sections
from score import geometry as voxel_checks
from witness import evaluate

from trasluz.core.hashing import sha256_file


def mean(s):
    return float(np.mean(list(s)))


def run(base, out):
    _, image, matrix = next(registered(base, ["t1"]))
    masks = load_nifti(base / "native.nii.gz")
    table = {}
    full = {}
    for tag in ["previous", *json.loads((out / "candidates.json").read_text())]:
        path = out / (tag + ".npz")
        verify_sidecar(path)
        model = read(path)
        discs = {k: v for k, v in model.items() if group(k) == "discs"}
        stats, conflicts = voxel_checks(model, masks)
        if tag == "previous":
            initial = model
            fixed = discs
        info = geometry(initial, model)
        trials = [
            evaluate(discs, image, matrix, seed=seed) for seed in (321, 719, 1123, 1213, 9019)
        ]
        matches = sections({k: discs if k == "final" else fixed for k in MODELS}, image, matrix)
        if set(matches["common_parts"]) != set(fixed) or not all(
            all(row.values()) for row in trials
        ):
            raise ValueError("Missing disc coverage on the development scan")
        if tag != "previous":
            for part, record in matches["parts"].items():
                if (
                    record["planes_zero_based"]
                    != full["previous"]["planes"]["parts"][part]["planes_zero_based"]
                ):
                    raise ValueError("Mismatched comparison planes")
        full[tag] = {
            "geometry": stats,
            "motion": info,
            "planes": matches,
            "trials": trials,
            "sha256": sha256_file(path),
        }
        area = mean(v["on_edge"] for t in trials for v in t.values())
        control = mean(v["displaced"] for t in trials for v in t.values())
        lengths = matches["summary"]["final"]
        table[tag] = {
            "dice": mean(stats[k]["dice"] for k in discs),
            "roughness": mean(stats[k]["roughness"] for k in discs),
            "max_mm": info["max_mm"],
            "area": area,
            "control": control,
            "sections": lengths["on_edge"],
            "shifted": lengths["displaced"],
            "difference": 0.5 * (area - control + lengths["on_edge"] - lengths["displaced"]),
        }
        v = table[tag]
        prior = table["previous"]
        v["eligible"] = bool(
            info["passed"]
            and not conflicts
            and info["max_mm"] <= 0.2201
            and all(s["closed"] and s["positive"] and s["components"] == 1 for s in stats.values())
            and v["dice"] >= prior["dice"] - 0.009
            and v["roughness"] <= prior["roughness"] * 1.04
            and area >= prior["area"] - 0.002
            and v["sections"] >= prior["sections"] - 0.002
        )
        print(tag, v, flush=True)
    for key, value in [("development", table), ("development_full", full)]:
        path = out / (key + ".json")
        dump(path, value)
        write_sidecar(path)


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
