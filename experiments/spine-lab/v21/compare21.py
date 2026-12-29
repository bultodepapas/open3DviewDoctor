"""Test three independent sequential recipes and a V20P-derived control."""

import argparse
import csv
import json
import platform
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

import numpy as np
import scipy
from assemble21 import METHODS, V20, predictions, score
from protocol21 import HIDDEN, KEYS, NAMES, SCENARIOS, SIZE, challenge
from surfaces21 import surfaces
from vtkmodules.vtkCommonCore import vtkVersion

from trasluz.core.hashing import sha256_file
from trasluz.core.recipe import Recipe

HERE = Path(__file__).resolve().parent
RESOURCES = HERE.parents[2] / "src/trasluz/app/resources"
SEEDS = tuple(range(2100, 2108))
VARIANTS = ("t", "u", "v")


def provenance():
    versions = {
        arm: Recipe.model_validate_json((RESOURCES / f"v21{arm}.json").read_bytes()).id
        for arm in VARIANTS
    }
    paths = [
        V20 / "p.py",
        V20 / "protocol20.py",
        *(
            HERE / name
            for name in (
                "protocol21.py",
                "assemble21.py",
                "surfaces21.py",
                "compare21.py",
                "t.py",
                "u.py",
                "v.py",
            )
        ),
    ]
    return {
        "seeds": SEEDS,
        "scenarios": SCENARIOS,
        "arms": tuple(METHODS),
        "recipe_ids": versions,
        "shape": SIZE,
        "hidden_cells": int(HIDDEN.sum()),
        "python": platform.python_version(),
        "numpy": np.__version__,
        "scipy": scipy.__version__,
        "vtk": vtkVersion.GetVTKVersion(),
        "machine": platform.machine(),
        "sources": {str(p.relative_to(HERE.parent)): sha256_file(p) for p in paths},
    }


def run_seed(seed):
    rows = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        for name in SCENARIOS:
            obs, truth = challenge(seed, name)
            trials = predictions(obs, pool)
            missing = sorted(set(KEYS) - set(obs.keys))
            unsupported = [k for k in missing if np.any(truth == k)]
            for arm, (arr, steps) in trials.items():
                order = [s["key"] for s in steps]
                _, failed = surfaces(arr, order)
                rows.append(
                    {
                        "seed": seed,
                        "scenario": name,
                        "arm": arm,
                        "failed": failed,
                        "omitted": missing,
                        "present_without_samples": unsupported,
                        "sha256": steps[-1]["sha256"],
                        "steps": steps,
                        **score(arr, truth),
                    }
                )
    return rows


def summary(path, records):
    with path.open("x", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(
            [
                "scenario",
                "arm",
                "n",
                "failed",
                "grid_hidden",
                "common_n",
                "mesh_hidden",
                *[f"xor_{name}" for name in NAMES],
                "wins_vs_p20",
                "ties_vs_p20",
                "losses_vs_p20",
            ]
        )
        for name in SCENARIOS:
            group = {(r["seed"], r["arm"]): r for r in records if r["scenario"] == name}
            valid = [s for s in SEEDS if not any(group[s, a]["failed"] for a in METHODS)]
            for arm in METHODS:
                full = [group[s, arm] for s in SEEDS]
                chosen = [group[s, arm] for s in valid]
                diffs = [group[s, arm]["hidden"] - group[s, "p20"]["hidden"] for s in valid]
                w.writerow(
                    [
                        name,
                        arm,
                        len(full),
                        sum(bool(r["failed"]) for r in full),
                        sum(r["hidden"] for r in full),
                        len(chosen),
                        sum(r["hidden"] for r in chosen) if chosen else "",
                        *[sum(r["xor"][g] for r in chosen) if chosen else "" for g in NAMES],
                        sum(d < 0 for d in diffs),
                        diffs.count(0),
                        sum(d > 0 for d in diffs),
                    ]
                )


def run(folder, workers):
    folder.mkdir(parents=True, exist_ok=False)
    meta = provenance()
    records = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for seed, batch in zip(SEEDS, pool.map(run_seed, SEEDS), strict=True):
            records.extend(batch)
            print("Scored", seed, "failures", sum(bool(x["failed"]) for x in batch), flush=True)
            clean = [r for r in batch if r["scenario"] == "clean" and r["arm"] in VARIANTS]
            if "demo" not in meta and all(not r["failed"] and not r["omitted"] for r in clean):
                meta["demo"] = seed
                (folder / "demo.json").write_text(
                    json.dumps(clean, indent=2, allow_nan=False) + "\n"
                )
                (folder / "manifest.json").write_text(json.dumps(meta, indent=2) + "\n")
    if "demo" not in meta:
        (folder / "manifest.json").write_text(json.dumps(meta, indent=2) + "\n")
    (folder / "results.json").write_text(json.dumps(records, indent=2, allow_nan=False) + "\n")
    summary(folder / "summary.csv", records)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--workers", type=int, choices=range(1, 5), default=3)
    args = parser.parse_args()
    run(args.folder, args.workers)
