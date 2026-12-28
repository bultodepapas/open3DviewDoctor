"""Paired area sampling across all generations, using the same scoring code and poses."""

import json
import re
import sys
from pathlib import Path

import numpy as np
from round3_fit import dump, input_view
from surface import read
from witness import evaluate

from trasluz.core.hashing import verify_sidecar

SEEDS = (321, 719, 1123, 1753, 2203)


def compare(base, out):
    reg = json.loads((base / "registration.json").read_text())
    models = {}
    for key in ("reference", "previous", "final"):
        path = out / (key + ".npz")
        verify_sidecar(path)
        models[key] = read(path)
    totals = {}
    raw = {}
    for name, step in reg["series"].items():
        if not step["accepted"] or not (name == "stir" or re.fullmatch("ax[0-9]+", name)):
            continue
        image, matrix = input_view(base, reg, name)
        rows = {
            tag: [evaluate(m, image, matrix, seed=seed) for seed in SEEDS]
            for tag, m in models.items()
        }
        raw[name] = rows
        common = sorted(
            set.intersection(
                *[{k for k, v in row.items() if v} for case in rows.values() for row in case]
            )
        )
        if not common:
            continue
        record = {"parts": common}
        scores = {}
        for tag, results in rows.items():
            record[tag] = {}
            for metric in ("on_edge", "displaced"):
                values = np.array([[r[k][metric] for k in common] for r in results])
                record[tag][metric] = float(values.mean())
                if metric == "on_edge":
                    scores[tag] = values
        delta = scores["final"] - scores["previous"]
        record.update(seed_delta=delta.mean(1).tolist(), part_delta=delta.mean(0).tolist())
        print(name, record, flush=True)
        totals[name] = record
    dump(out / "repeats.json", raw)
    dump(out / "paired.json", totals)


if __name__ == "__main__":
    compare(*map(Path, sys.argv[1:]))
