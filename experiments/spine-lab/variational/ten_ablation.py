"""Repeat the paired experiment after removing all intersecting-ray measurements."""

import csv
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import ten_core
import ten_models
import ten_scenes
import ten_trial
from paired_stats import summarize

from trasluz.core.hashing import sha256_file

CASES = tuple(c for c in ten_scenes.CASES if c != "parallel")
KEYS = ("hidden", "surface")


def replay(seed):
    rows = []
    for case in ten_scenes.CASES:
        ref, _, truth, clean = ten_scenes.scene(seed, case)
        k = ten_scenes.MIDDLE
        full = ten_core.prepare(ref, [])
        hold = ten_core.prepare(ten_trial.erase(ref, k), [], hidden=(k,))
        target = ten_trial.surface(np.moveaxis(truth.data, 2, 0), full.spacing)
        diagonal = np.linalg.norm(full.spacing * np.array(full.pilot.shape))
        for key in ten_models.METHODS:
            x = ten_models.estimate(full, key)
            y = ten_models.estimate(hold, key)
            pred = y[k * ten_core.FACTOR] if key == "linear" else hold.project(y)[k]
            plane = abs(pred - clean[:, :, k]).mean()
            surface = ten_trial.shape_errors(target, ten_trial.surface(x, full.spacing), diagonal)[
                0
            ]
            rows.append([seed, case, key, plane, surface])
    return rows


def proof(folder):
    full = ten_trial.verify(folder)
    table = folder / "parallel.csv"
    with table.open() as f:
        rows = list(csv.DictReader(f))
    parallel = {(int(r["seed"]), r["case"], r["method"]): r for r in rows}
    if len(rows) != len(parallel) or set(parallel) != {k for k in full if k[1] in ten_scenes.CASES}:
        raise ValueError("Missing ablation")
    for (seed, case, method), row in parallel.items():
        if (case == "parallel" or method == "linear") and any(
            float(row[k]) != float(full[seed, case, method][k]) for k in KEYS
        ):
            raise ValueError("Identical-input control changed")
    stats = {}
    for k in KEYS:
        stats[k] = {}
        for m in ten_models.METHODS:
            before, after = (
                np.array([[float(i[s, c, m][k]) for c in CASES] for s in ten_trial.TEST])
                for i in (parallel, full)
            )
            stats[k][m] = {
                "summary": summarize(before, after),
                "parallel": before.mean(0).tolist(),
                "combined": after.mean(0).tolist(),
            }
    return {
        "cases": list(CASES),
        "stats": stats,
        "table": sha256_file(table),
        "reference": sha256_file(folder / "receipt.json"),
        "code": sha256_file(Path(__file__)),
    }


def verify(folder):
    data = proof(folder)
    if data != json.loads((folder / "parallel.json").read_bytes()):
        raise ValueError("Changed ablation")
    return data


def run(folder):
    ten_trial.verify(folder)
    src = sha256_file(Path(__file__))
    with (
        (folder / "parallel.csv").open("x") as stream,
        ProcessPoolExecutor(max_workers=3) as workers,
    ):
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(("seed", "case", "method", *KEYS))
        for rows in workers.map(replay, ten_trial.TEST):
            writer.writerows(rows)
    if src != sha256_file(Path(__file__)):
        raise ValueError("Code changed")
    with (folder / "parallel.json").open("x") as f:
        f.write(json.dumps(proof(folder), indent=2, allow_nan=False) + "\n")
    verify(folder)


if __name__ == "__main__":
    run(Path(sys.argv[1]))
