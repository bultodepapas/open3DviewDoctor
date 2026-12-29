"""Run all four synthetic methods on the same observations, then assess their display meshes."""

import argparse
import csv
import json
import platform
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

import numpy as np
import p
import q
import r
import s
import scipy
from protocol20 import GROUPS, HIDDEN, NAMES, PLANES, SCENARIOS, SIZE, challenge
from scipy import ndimage as ndi
from surfaces20 import surfaces
from vtkmodules.vtkCommonCore import vtkVersion

from trasluz.core.hashing import sha256_bytes, sha256_file
from trasluz.core.recipe import Recipe

SEEDS = tuple(range(2000, 2008))
METHODS = {"p": p.propose, "q": q.propose, "r": r.propose, "s": s.propose}
ARMS = ("base", *METHODS)
HERE = Path(__file__).resolve().parent
RESOURCES = HERE.parents[2] / "src/trasluz/app/resources"


def predictions(obs, pool):
    primary, cross, _, base = obs
    if cross is not None and not np.array_equal(primary[PLANES], cross[:, :, PLANES]):
        raise ValueError("Inconsistent native labels")
    futures = {key: pool.submit(method, *obs) for key, method in METHODS.items()}
    control = base.copy()
    if cross is not None:
        control[PLANES] = cross
    results = {"base": (control, {})}
    for arm, work in futures.items():
        labels, notes = work.result()
        if labels.shape != SIZE or labels.dtype != np.uint8:
            raise ValueError(f"{arm}: unexpected grid")
        if not np.array_equal(labels[:, :, PLANES], primary) or (
            cross is not None and not np.array_equal(labels[PLANES], cross)
        ):
            raise ValueError(f"{arm}: changed a measured plane")
        if set(np.unique(labels)) != set(np.unique(control)):
            raise ValueError(f"{arm}: unsupported or missing label")
        json.dumps(notes, allow_nan=False)
        results[arm] = labels, notes
    return results


def score(arr, truth):
    wrong = arr != truth
    # Count a substitution between distinct instances against both of them.
    values = {
        i: int(np.count_nonzero(((arr == i) ^ (truth == i)) & HIDDEN))
        for ids in GROUPS
        for i in ids
    }
    return {
        "hidden": int(np.count_nonzero(wrong & HIDDEN)),
        "all": int(wrong.sum()),
        "xor": dict(zip(NAMES, [sum(values[k] for k in keys) for keys in GROUPS], strict=True)),
        "part_xor": values,
    }


def run_seed(seed):
    records = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        for scenario in SCENARIOS:
            obs, truth = challenge(seed, scenario)
            trials = predictions(obs, pool)
            for arm, (arr, notes) in trials.items():
                digest = sha256_bytes(arr.tobytes())
                _, failed = surfaces(arr, truth)
                records.append(
                    {
                        "seed": seed,
                        "scenario": scenario,
                        "arm": arm,
                        "sha256": digest,
                        "failed": failed,
                        "decision": notes,
                        "nerve_components": [ndi.label(arr == key)[1] for key in GROUPS[2]],
                        **score(arr, truth),
                    }
                )
    return records


def summary(path, rows):
    with path.open("x", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(
            [
                "scenario",
                "arm",
                "shapes",
                "failed",
                "grid_hidden",
                "common_n",
                "mesh_hidden",
                "mesh_all",
                *[f"xor_{g}" for g in NAMES],
                "wins_vs_base",
                "ties_vs_base",
                "losses_vs_base",
            ]
        )
        for scenario in SCENARIOS:
            group = {(row["seed"], row["arm"]): row for row in rows if row["scenario"] == scenario}
            valid = [seed for seed in SEEDS if not any(group[seed, a]["failed"] for a in ARMS)]
            for arm in ARMS:
                paired = [group[i, arm] for i in valid]
                delta = [group[i, arm]["hidden"] - group[i, "base"]["hidden"] for i in valid]
                w.writerow(
                    [
                        scenario,
                        arm,
                        len(SEEDS),
                        sum(bool(group[i, arm]["failed"]) for i in SEEDS),
                        sum(group[i, arm]["hidden"] for i in SEEDS),
                        len(paired),
                        sum(row["hidden"] for row in paired) if paired else "",
                        sum(row["all"] for row in paired) if paired else "",
                        *[
                            sum(row["xor"][family] for row in paired) if paired else ""
                            for family in NAMES
                        ],
                        sum(d < 0 for d in delta),
                        delta.count(0),
                        sum(d > 0 for d in delta),
                    ]
                )


def run(folder, workers):
    folder.mkdir(parents=True, exist_ok=False)
    recipe_ids = {
        arm: Recipe.model_validate_json((RESOURCES / f"v20{arm}.json").read_bytes()).id
        for arm in METHODS
    }
    meta = {
        "seeds": SEEDS,
        "scenarios": SCENARIOS,
        "arms": ARMS,
        "recipe_ids": recipe_ids,
        "shape": SIZE,
        "hidden_cells": int(HIDDEN.sum()),
        "python": platform.python_version(),
        "numpy": np.__version__,
        "scipy": scipy.__version__,
        "vtk": vtkVersion.GetVTKVersion(),
        "machine": platform.machine(),
        "sources": {
            name: sha256_file(HERE / name)
            for name in (
                "p.py",
                "q.py",
                "r.py",
                "s.py",
                "protocol20.py",
                "surfaces20.py",
                "compare20.py",
            )
        },
    }
    records = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for seed, batch in zip(SEEDS, pool.map(run_seed, SEEDS), strict=True):
            records.extend(batch)
            print("Checked", seed, "failures", sum(bool(x["failed"]) for x in batch), flush=True)
    # First eligible complete example, independent of the error ranking.
    meta["demo"] = next(
        (
            i
            for i in SEEDS
            if all(
                not row["failed"]
                for row in records
                if row["scenario"] == "clean" and row["seed"] == i and row["arm"] in METHODS
            )
        ),
        None,
    )
    for key, value in [("manifest", meta), ("results", records)]:
        (folder / f"{key}.json").write_text(json.dumps(value, indent=2, allow_nan=False) + "\n")
    summary(folder / "summary.csv", records)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--workers", type=int, default=2, choices=(1, 2, 3, 4))
    args = parser.parse_args()
    run(args.folder, args.workers)
