"""Paired synthetic interface trial. Supply a fresh output directory, never an exam."""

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
LAB = HERE.parent
sys.path[:0] = [str(LAB / "v17"), str(LAB / "v18")]
from compare17 import DEFINITIONS, geometry, studio_job
from compare18 import scores
from interface19 import compare
from protocol17 import HIDDEN, LABELS, PLANES, SIZE
from stress19 import SCENARIOS, SEEDS, challenge

ARMS = ("ij", "l", "m", "n", "o")
DEMO_ARMS = ("ij", "m", "n", "o")
TWINS = ("patch", "real", "weak_false", "weak_real")


def manifest():
    paths = {
        "v17": ["protocol17.py", "compare17.py", "i.py", "j.py", "k.py"],
        "v18": ["hybrid18.py", "compare18.py", "stress18.py"],
        "v19": ["stress19.py", "interface19.py", "compare19.py", "preview19.py", "sections19.html"],
    }
    return {
        "seeds": SEEDS,
        "arms": ARMS,
        "scenarios": SCENARIOS,
        "demo": None,
        "python": platform.python_version(),
        "machine": platform.machine(),
        "numpy": np.__version__,
        "scipy": scipy.__version__,
        "vtk": vtkVersion.GetVTKVersion(),
        "sources": {
            f"{directory}/{name}": sha256_file(LAB / directory / name)
            for directory, names in paths.items()
            for name in names
        },
        "recipe_ids": {
            arm: Recipe.model_validate_json((DEFINITIONS / name).read_bytes()).id
            for arm, name in [("l", "v18l.json"), ("o", "v19o.json")]
        },
    }


def predict(case, signal):
    args = case.primary, case.image, case.cross, case.baseline, signal
    for x in args:
        if x is not None:
            x.flags.writeable = False
    return compare(*args)


def assess(labels, truth):
    meshes, record = geometry(labels, truth)
    if not meshes:
        return None, record["failed"]
    occ = np.zeros_like(labels)
    grid = Volume(labels, np.eye(4))
    for mesh, n in meshes.values():
        occ[revoxelise(mesh, grid)] = n
    return occ, []


def evaluate_seed(seed):
    cache = {}
    rows = []
    clean, _, _ = challenge(seed, "clean")
    for scenario in SCENARIOS:
        case, signal, region = challenge(seed, scenario)
        candidates = predict(case, signal)
        # The reference and intervention masks enter only after all proposals are fixed.
        local = HIDDEN & region if region is not None else None
        target = None
        if scenario in (*TWINS, "single"):
            target = np.zeros(SIZE, dtype=bool)
            target[:, PLANES] = case.cross != clean.cross
            if int(target.sum()) != (2 if scenario == "single" else 16):
                raise ValueError("Unexpected intervention size")
        truth_hash = sha256_bytes(case.truth.tobytes())
        for arm in ARMS:
            labels, note = candidates[arm]
            if (
                labels.shape != SIZE
                or labels.dtype != np.uint8
                or set(np.unique(labels)) != {0, *LABELS}
            ):
                raise ValueError("Invalid proposal")
            digest = sha256_bytes(labels.tobytes())
            # Geometry checks compare component counts with truth. Never reuse a verdict
            # across different truths, even if all observations and proposals match.
            key = truth_hash, digest
            if key not in cache:
                cache[key] = assess(labels, case.truth)
            occupied, failed = cache[key]
            row = {
                "seed": seed,
                "scenario": scenario,
                "arm": arm,
                "sha256": digest,
                "labels": scores(labels, case.truth, local),
                "failed": failed,
                "decision": note,
                "local_cells": int(local.sum()) if local is not None else None,
                "direct_cells": int(target.sum()) if target is not None else None,
                "direct_labels": int((labels != case.truth)[target].sum())
                if target is not None
                else None,
            }
            if occupied is not None:
                row["mesh"] = scores(occupied, case.truth, local)
                row["roundtrip_changes"] = int((occupied != labels).sum())
                if target is not None:
                    row["direct_mesh"] = int((occupied != case.truth)[target].sum())
            rows.append(row)
    by_key = {(r["scenario"], r["arm"]): r for r in rows}
    for arm in ARMS:
        weak = [by_key[name, arm] for name in ("weak_false", "weak_real")]
        if any(weak[0][k] != weak[1][k] for k in ("sha256", "decision")):
            raise ValueError("Indistinguishable inputs yielded different answers")
        if arm != "o" and len({by_key[name, arm]["sha256"] for name in TWINS}) != 1:
            raise ValueError("A geometric comparator used secondary intensity")
    return rows


def demonstration(folder, seed, rows, ids):
    """First complete paired example with a disputed edge. Never rank by score."""
    selected = {(r["scenario"], r["arm"]): r for r in rows}
    if not selected["patch", "o"]["decision"]["flagged"]:
        return None
    if any(selected[name, arm]["failed"] for name in TWINS for arm in DEMO_ARMS):
        return None
    for name in TWINS:
        case, signal, _ = challenge(seed, name)
        candidates = predict(case, signal)
        (folder / name).mkdir()
        for arm in DEMO_ARMS:
            labels, _ = candidates[arm]
            if sha256_bytes(labels.tobytes()) != selected[name, arm]["sha256"]:
                raise ValueError("Unrepeatable candidate")
            meshes, record = geometry(labels, case.truth)
            if record["failed"]:
                raise ValueError(record["failed"])
            studio_job(folder / name / arm, meshes, case.image, arm, ids.get(arm))
    return {"seed": seed, "scenarios": TWINS, "arms": DEMO_ARMS}


def write_summary(path, rows):
    """Mesh totals use the common passing set. Grid totals include all rejected proposals."""
    with path.open("x", newline="") as output:
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow(
            [
                "scenario",
                "arm",
                "n",
                "failed",
                "common",
                "grid_hidden",
                "grid_local",
                "mesh_hidden",
                "mesh_local",
                "mesh_outside",
                "local_cells",
                "direct_wrong",
                "direct_cells",
                "wins_hidden_vs_m",
                "ties_hidden_vs_m",
                "losses_hidden_vs_m",
                "flagged",
                "primary",
                "secondary",
                "unresolved",
                "upstream_fallback",
            ]
        )
        for name in SCENARIOS:
            group = {(r["seed"], r["arm"]): r for r in rows if r["scenario"] == name}
            valid = [s for s in SEEDS if all(not group[s, a]["failed"] for a in ARMS)]
            for arm in ARMS:
                full = [group[s, arm] for s in SEEDS]
                paired = [group[s, arm] for s in valid]

                def total(key, field=None, paired=paired):
                    values = [r[key][field] if field else r.get(key) for r in paired]
                    return sum(values) if values and None not in values else ""

                hidden = total("mesh", "hidden")
                local = total("mesh", "local")
                diff = [
                    group[s, arm]["mesh"]["hidden"] - group[s, "m"]["mesh"]["hidden"] for s in valid
                ]
                writer.writerow(
                    [
                        name,
                        arm,
                        len(full),
                        sum(bool(r["failed"]) for r in full),
                        len(valid),
                        sum(r["labels"]["hidden"] for r in full),
                        sum(r["labels"]["local"] for r in full)
                        if full[0]["local_cells"] is not None
                        else "",
                        hidden,
                        local,
                        hidden - local if local != "" else "",
                        total("local_cells"),
                        total("direct_mesh"),
                        total("direct_cells"),
                        sum(d < 0 for d in diff),
                        diff.count(0),
                        sum(d > 0 for d in diff),
                        *[
                            sum(r["decision"].get(key, 0) for r in paired)
                            if arm in ("n", "o")
                            else ""
                            for key in ("flagged", "primary", "secondary", "unresolved")
                        ],
                        sum(r["decision"].get("action") == "upstream_fallback" for r in paired)
                        if arm in ("n", "o")
                        else "",
                    ]
                )


def evaluate(folder):
    folder.mkdir(parents=True, exist_ok=False)
    meta = manifest()
    rows = []
    for seed in SEEDS:
        batch = evaluate_seed(seed)
        rows.extend(batch)
        if meta["demo"] is None:
            meta["demo"] = demonstration(folder, seed, batch, meta["recipe_ids"])
        print("Scored", seed, flush=True)
    for name, data in (("manifest", meta), ("results", rows)):
        (folder / f"{name}.json").write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
    write_summary(folder / "summary.csv", rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    evaluate(parser.parse_args().folder)
