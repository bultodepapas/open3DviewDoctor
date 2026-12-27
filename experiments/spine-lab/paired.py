"""Paired contrast checks with fresh sampling, fixed poses, fixed geometry and common coverage."""

import json
import sys
from pathlib import Path

import numpy as np
from surface import read
from witness import evaluate

from trasluz.core.hashing import sha256_file
from trasluz.core.volume import load_nifti


def paired(base, out, names):
    reg = json.loads((base / "registration.json").read_text())
    models = {k: read(out / (k + ".npz")) for k in ["reference", "final"]}
    repeat = {}
    for name in names:
        step = reg["series"][name]
        if not step["accepted"]:
            continue
        image = base / f"{name}.nii.gz"
        if sha256_file(image) != reg["inputs"][image.name]:
            raise ValueError("Image changed")
        vol = load_nifti(image)
        repeat[name] = {}
        for tag, parts in models.items():
            rows = [
                evaluate(parts, vol, np.array(step["matrix"]), seed=seed)
                for seed in (321, 719, 1123, 1753, 2203)
            ]
            repeat[name][tag] = rows
        print("finished", name, flush=True)
    (out / "repeats.json").write_text(json.dumps(repeat, allow_nan=False))
    return repeat


def dist(data):
    common = {
        name: sorted(
            set.intersection(
                *[{k for k, r in row.items() if r} for rows in results.values() for row in rows]
            )
        )
        for name, results in data.items()
    }
    output = {}
    for name in data:
        if not common[name]:
            continue

        def column(tag, metric, name=name):
            return np.array([[row[k][metric] for k in common[name]] for row in data[name][tag]])

        a, b = (column(tag, "on_edge") for tag in ("reference", "final"))
        c, d = (column(tag, "displaced") for tag in ("reference", "final"))
        delta = (b - a).mean(1)
        output[name] = {
            "parts": common[name],
            "reference": a.mean().item(),
            "final": b.mean().item(),
            "reference_displaced": c.mean().item(),
            "final_displaced": d.mean().item(),
            "delta_min": delta.min().item(),
            "delta_max": delta.max().item(),
            "part_deltas": (b - a).mean(0).tolist(),
        }
    return output


if __name__ == "__main__":
    base, out = map(Path, sys.argv[1:3])
    result = dist(paired(base, out, sys.argv[3:]))
    (out / "paired.json").write_text(json.dumps(result, indent=2, allow_nan=False))
    print(json.dumps(result, indent=2))
