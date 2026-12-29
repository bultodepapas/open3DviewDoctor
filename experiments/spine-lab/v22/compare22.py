"""Paired V22 comparison. Rebuild complete assemblies with the V21 display checks."""

import argparse
import csv
import json
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

import numpy as np
from protocol22 import DISCS, HERE, review, start

# isort: split
import w
import x
import y
from assemble21 import score
from compare21 import RESOURCES
from compare21 import provenance as parent_provenance
from protocol21 import HIDDEN, KEYS
from stress22 import CONDITIONS, SEEDS, trial
from surfaces21 import surfaces

from trasluz.core.hashing import sha256_bytes, sha256_file
from trasluz.core.recipe import Recipe

METHODS = {"w": w.refine, "x": x.refine, "y": y.refine}
ARMS = ("t", *METHODS)


def recipe_path(arm):
    return RESOURCES / ("v21t.json" if arm == "t" else f"v22{arm}.json")


def provenance():
    meta = parent_provenance()
    meta.update(seeds=SEEDS, scenarios=CONDITIONS, arms=ARMS)
    meta["recipe_ids"] = {
        arm: Recipe.model_validate_json(recipe_path(arm).read_bytes()).id for arm in ARMS
    }
    for name in ("protocol22", "stress22", "compare22", *METHODS):
        meta["sources"][f"v22/{name}.py"] = sha256_file(HERE / f"{name}.py")
    return meta


def disc_scores(arr, base, truth, keys):
    details = []
    for key in DISCS:
        before = base == key
        after = arr == key
        target = truth == key
        edit = (before ^ after) & HIDDEN
        details.append(
            {
                "key": key,
                "supported": key in keys,
                "extra": int((after & ~target & HIDDEN).sum()),
                "missing": int((~after & target & HIDDEN).sum()),
                "fixed": int((edit & (after == target)).sum()),
                "introduced": int((edit & (after != target)).sum()),
            }
        )
    return details


def run_seed(seed):
    rows = []
    with ThreadPoolExecutor(max_workers=3) as pool:
        for name in CONDITIONS:
            obs, truth = trial(seed, name)
            base = start(obs)
            jobs = {a: pool.submit(review, obs, base, fn) for a, fn in METHODS.items()}
            predictions = {"t": (base, []), **{a: j.result() for a, j in jobs.items()}}
            missing = sorted(set(KEYS) - set(obs.keys))
            unsupported = [k for k in missing if np.any(truth == k)]
            checked = {}
            frozen = np.where(np.isin(base, DISCS), 0, base)
            for arm, (arr, steps) in predictions.items():
                if not np.array_equal(arr[obs.fixed], obs.known[obs.fixed]):
                    raise ValueError("Changed a sampled label")
                if not np.array_equal(frozen, np.where(np.isin(arr, DISCS), 0, arr)):
                    raise ValueError("Changed an object other than a disc")
                digest = sha256_bytes(arr.tobytes())
                if digest not in checked:
                    _, checked[digest] = surfaces(arr, obs.keys)
                details = disc_scores(arr, base, truth, obs.keys)
                metrics = score(arr, truth)
                if sum(d["missing"] + d["extra"] for d in details) != metrics["xor"]["disc"]:
                    raise ValueError("Inconsistent disc scoring")
                rows.append(
                    {
                        "seed": seed,
                        "scenario": name,
                        "arm": arm,
                        "sha256": digest,
                        "failed": checked[digest],
                        "omitted": missing,
                        "present_without_samples": unsupported,
                        "steps": steps,
                        "discs": details,
                        **metrics,
                    }
                )
    return rows


def summary(path, records):
    with path.open("x", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(
            [
                "scenario",
                "arm",
                "n",
                "failed",
                "grid_hidden",
                "grid_disc_xor",
                "common_n",
                "mesh_hidden",
                "mesh_disc_xor",
                "disc_1",
                "disc_2",
                "disc_3",
                "extra",
                "missing",
                "fixed",
                "introduced",
                "wins",
                "ties",
                "losses",
            ]
        )
        for name in CONDITIONS:
            group = {(r["seed"], r["arm"]): r for r in records if r["scenario"] == name}
            valid = [s for s in SEEDS if not any(group[s, a]["failed"] for a in ARMS)]
            for arm in ARMS:
                full = [group[s, arm] for s in SEEDS]
                chosen = [group[s, arm] for s in valid]
                details = [d for r in chosen for d in r["discs"] if d["supported"]]
                diffs = [d["introduced"] - d["fixed"] for d in details]
                stats = [
                    sum(r["hidden"] for r in chosen),
                    sum(r["xor"]["disc"] for r in chosen),
                    *[sum(r["part_xor"][k - 1] for r in chosen) for k in DISCS],
                    *[
                        sum(d[key] for d in details)
                        for key in ("extra", "missing", "fixed", "introduced")
                    ],
                    sum(d < 0 for d in diffs),
                    diffs.count(0),
                    sum(d > 0 for d in diffs),
                ]
                writer.writerow(
                    [
                        name,
                        arm,
                        len(full),
                        sum(bool(r["failed"]) for r in full),
                        sum(r["hidden"] for r in full),
                        sum(r["xor"]["disc"] for r in full),
                        len(chosen),
                        *(stats if chosen else [""] * len(stats)),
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
            clean = [r for r in batch if r["scenario"] == "clean"]
            if "demo" not in meta and all(not r["failed"] and not r["omitted"] for r in clean):
                meta["demo"] = seed
                (folder / "demo.json").write_text(
                    json.dumps(clean, indent=2, allow_nan=False) + "\n"
                )
                (folder / "manifest.json").write_text(json.dumps(meta, indent=2) + "\n")
    if "demo" not in meta:
        (folder / "manifest.json").write_text(json.dumps(meta, indent=2) + "\n")
    if (
        meta["sources"] != provenance()["sources"]
        or meta["recipe_ids"] != provenance()["recipe_ids"]
    ):
        raise ValueError("Comparison inputs changed during evaluation")
    (folder / "results.json").write_text(json.dumps(records, indent=2, allow_nan=False) + "\n")
    summary(folder / "summary.csv", records)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--workers", type=int, choices=range(1, 5), default=3)
    args = parser.parse_args()
    run(args.folder, args.workers)
