"""Compare reconstructions on two disjoint cohorts of eight synthetic shapes."""

from __future__ import annotations

import argparse
import csv
import json
import platform
import sys
from pathlib import Path

import numpy as np
import scipy
from vtkmodules.vtkCommonCore import vtkVersion

from trasluz.core.hashing import sha256_bytes, sha256_file
from trasluz.core.recipe import Recipe
from trasluz.core.volume import Volume
from trasluz.mesh.voxelise import revoxelise

HERE = Path(__file__).resolve().parent
V17 = HERE.parent / "v17"
sys.path.insert(0, str(V17))
from compare17 import DEFINITIONS, geometry, studio_job
from hybrid18 import checkpoints
from protocol17 import HIDDEN, LABELS, PLANES, SIZE, candidate
from stress18 import SCENARIOS, SEEDS, challenge

ARMS = ("base", "i", "j", "k", "ij", "ijk", "l")
DEMO = ("base", "k", "ijk", "l")
FOLLOWUP = tuple(range(1816, 1824))


def scores(labels, truth, local):
    wrong = labels != truth
    return {
        "hidden": int(wrong[HIDDEN].sum()),
        "local": int(wrong[local].sum()) if local is not None else None,
        "all": int(wrong.sum()),
        "native": int(wrong[PLANES].sum()),
    }


def proposals(case, followup=False):
    for arr in (case.primary, case.image, case.cross, case.baseline):
        if arr is not None:
            arr.flags.writeable = False
    return {
        "base": (case.baseline, {}),
        "j": candidate("j", case),
        "k": candidate("k", case),
        **checkpoints(case.primary, case.image, case.cross, case.baseline, followup=followup),
    }


def evaluate(folder, followup=False):
    folder.mkdir(parents=True, exist_ok=False)
    arms = (*ARMS, "m") if followup else ARMS
    demo_arms = (*DEMO, "m") if followup else DEMO
    seeds = FOLLOWUP if followup else SEEDS
    recipes = {code: DEFINITIONS / f"v17{code}.json" for code in "ijk"}
    recipes["l"] = DEFINITIONS / "v18l.json"
    ids = {code: Recipe.model_validate_json(path.read_text()).id for code, path in recipes.items()}
    sources = [V17 / name for name in ("protocol17.py", "compare17.py", "i.py", "j.py", "k.py")] + [
        HERE / name
        for name in (
            "stress18.py",
            "hybrid18.py",
            "compare18.py",
            "preview18.py",
            "sections18.html",
        )
    ]
    provenance = {
        "seeds": seeds,
        "scenarios": SCENARIOS,
        "arms": arms,
        "demo": None,
        "recipe_ids": ids,
        "python": platform.python_version(),
        "machine": platform.machine(),
        "numpy": np.__version__,
        "scipy": scipy.__version__,
        "vtk": vtkVersion.GetVTKVersion(),
        "sources": {str(path.relative_to(HERE.parent)): sha256_file(path) for path in sources},
    }
    rows = []
    for seed in seeds:
        cache = {}
        for scenario in SCENARIOS:
            case, region = challenge(seed, scenario)
            trials = proposals(case, followup)
            local = HIDDEN & region if region is not None else None
            demo = scenario == "local_warp" and provenance["demo"] is None
            examples = {}
            for arm in arms:
                labels, notes = trials[arm]
                if (
                    labels.shape != SIZE
                    or labels.dtype != np.uint8
                    or set(np.unique(labels)) != {0, *LABELS}
                ):
                    raise ValueError("Invalid label grid")
                digest = sha256_bytes(labels.tobytes())
                # Cache only geometry within one shape. Score the current region every time.
                if digest not in cache or (demo and arm in demo_arms):
                    meshes, record = geometry(labels, case.truth)
                    occupied = None
                    if meshes:
                        grid = Volume(labels, np.eye(4))
                        occupied = np.zeros_like(labels)
                        for mesh, label in meshes.values():
                            occupied[revoxelise(mesh, grid)] = label
                        if demo and arm in demo_arms:
                            examples[arm] = meshes
                    cache[digest] = occupied, record["failed"], record["overlap"]
                occupied, failed, overlap = cache[digest]
                row = {
                    "seed": seed,
                    "scenario": scenario,
                    "arm": arm,
                    "sha256": digest,
                    "hidden_cells": int(HIDDEN.sum()),
                    "local_cells": int(local.sum()) if local is not None else None,
                    "labels": scores(labels, case.truth, local),
                    "changed": int((labels != case.baseline).sum()),
                    "native_changed": int((labels[PLANES] != case.primary).sum()),
                    "failed": failed,
                    "overlap": overlap,
                    "decision": notes,
                }
                if occupied is not None:
                    row["mesh"] = scores(occupied, case.truth, local)
                    row["roundtrip_changes"] = int((labels != occupied).sum())
                    row["part_xor_hidden"] = {
                        str(n): int(((occupied == n) ^ (case.truth == n))[HIDDEN].sum())
                        for n in LABELS
                    }
                rows.append(row)
            # Select the first complete set that passes every mesh check, regardless of score.
            if demo and len(examples) == len(demo_arms):
                provenance["demo"] = {"seed": seed, "scenario": scenario, "arms": demo_arms}
                for arm, meshes in examples.items():
                    studio_job(folder / arm, meshes, case.image, arm, ids.get(arm))
        print("Scored", seed, flush=True)
    (folder / "manifest.json").write_text(json.dumps(provenance, indent=2) + "\n")
    (folder / "results.json").write_text(json.dumps(rows, indent=2, allow_nan=False) + "\n")
    write_summary(folder / "summary.csv", rows, seeds, arms)


def write_summary(path, rows, seeds, arms):
    with path.open("x", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(
            [
                "scenario",
                "arm",
                "n",
                "failed_mesh",
                "roundtrip_changes",
                "hidden_cells",
                "mesh_hidden",
                "local_cells",
                "mesh_local",
                "mesh_native",
                "mesh_all",
                "wins_vs_base",
                "ties_vs_base",
                "losses_vs_base",
                "wins_vs_ijk",
                "ties_vs_ijk",
                "losses_vs_ijk",
            ]
        )
        for scenario in SCENARIOS:
            group = {(r["arm"], r["seed"]): r for r in rows if r["scenario"] == scenario}
            for arm in arms:
                valid = [group[arm, s] for s in seeds if not group[arm, s]["failed"]]
                local = valid and valid[0]["local_cells"] is not None
                paired = []
                for other in ("base", "ijk"):
                    delta = [
                        r["mesh"]["hidden"] - group[other, r["seed"]]["mesh"]["hidden"]
                        for r in valid
                        if not group[other, r["seed"]]["failed"]
                    ]
                    paired.extend(
                        [sum(d < 0 for d in delta), delta.count(0), sum(d > 0 for d in delta)]
                    )
                writer.writerow(
                    [
                        scenario,
                        arm,
                        len(seeds),
                        len(seeds) - len(valid),
                        sum(r["roundtrip_changes"] for r in valid),
                        sum(r["hidden_cells"] for r in valid),
                        sum(r["mesh"]["hidden"] for r in valid),
                        sum(r["local_cells"] for r in valid) if local else "",
                        sum(r["mesh"]["local"] for r in valid) if local else "",
                        sum(r["mesh"]["native"] for r in valid),
                        sum(r["mesh"]["all"] for r in valid),
                        *paired,
                    ]
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument(
        "--followup", action="store_true", help="Test the selective veto on new shapes"
    )
    args = parser.parse_args()
    evaluate(args.folder, args.followup)
