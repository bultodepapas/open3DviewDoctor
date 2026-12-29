"""Follow-up on new synthetic seeds. Keep the ten-way comparison frozen."""

import csv
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import ten_core
import ten_models
import ten_scenes
import ten_transfer
import ten_trial
from paired_stats import summarize
from simultaneous import simultaneous

from trasluz.core.hashing import sha256_file

SEEDS = tuple(range(12301, 12313))
CASES = (*ten_scenes.CASES, *ten_transfer.CASES)
NAMES = ("fusion", "mixture", "tensor", "average", "adaptive")


def combine(p, mixture, tensor):
    """Favor diffusion near large gradients. The gate never reads test targets."""
    pitch = p.spacing / np.median(p.spacing)
    energy = sum(g**2 for g in np.gradient(p.pilot, *pitch))
    t = 0.12 + 2 * float(p.sigma)
    weight = energy**2 / (energy**2 + t**4)
    return mixture + weight * (tensor - mixture)


def candidates(p):
    a = ten_models.estimate(p, "mixture")
    b = ten_models.estimate(p, "tensor")
    return {
        "fusion": p.pilot,
        "mixture": a,
        "tensor": b,
        "average": (a + b) / 2,
        "adaptive": combine(p, a, b),
    }


def measure(seed):
    output = []
    for case in CASES:
        if case in ten_transfer.CASES:
            ref, others, actual, target = ten_transfer.scene(seed, case)
        else:
            ref, others, truth, clean = ten_scenes.scene(seed, case)
            actual = np.moveaxis(truth.data, 2, 0)
            target = clean[:, :, 4]
        p = ten_core.prepare(ref, others)
        masked = ten_core.prepare(ten_trial.erase(ref, 4), others, hidden=(4,))
        inserted = np.broadcast_to(
            (np.arange(len(actual)) % ten_core.FACTOR != 0)[:, None, None], actual.shape
        )
        edge = inserted & (np.linalg.norm(np.gradient(actual), axis=0) >= 0.12)
        shape = ten_trial.surface(actual, p.spacing)
        diagonal = np.linalg.norm(p.spacing * np.array(actual.shape))
        predictions = candidates(masked)
        for name, x in candidates(p).items():
            err = abs(x - actual)
            hidden = abs(masked.project(predictions[name])[4] - target)
            surface, tail = ten_trial.shape_errors(shape, ten_trial.surface(x, p.spacing), diagonal)
            output.append(
                [
                    seed,
                    case,
                    name,
                    err[inserted].mean(),
                    err[edge].mean(),
                    hidden.mean(),
                    surface,
                    tail,
                ]
            )
    return output


def sources():
    return {
        **ten_trial.codes(),
        **{n: sha256_file(ten_trial.HERE / n) for n in ("ten_blend.py", "ten_transfer.py")},
    }


def report(path):
    with path.open() as stream:
        rows = list(csv.DictReader(stream))
    idx = {(int(r["seed"]), r["case"], r["method"]): r for r in rows}
    if len(rows) != len(idx) or set(idx) != {
        (s, c, m) for s in SEEDS for c in CASES for m in NAMES
    }:
        raise ValueError("Incomplete follow-up")
    result = {"code": sources(), "table": sha256_file(path), "metrics": {}}
    refs, challengers, tests = [], [], []
    for metric in ten_trial.METRICS:
        data = {
            m: np.array([[float(idx[s, c, m][metric]) for c in CASES] for s in SEEDS])
            for m in NAMES
        }
        by_metric = {}
        for m in NAMES[:-1]:
            stats = summarize(data[m], data["adaptive"])
            stats["case_means"] = data[m].mean(0).tolist()
            by_metric[m] = stats
            refs.append(data[m].mean(1))
            challengers.append(data["adaptive"].mean(1))
            tests.append(stats)
        by_metric["adaptive"] = {"case_means": data["adaptive"].mean(0).tolist()}
        result["metrics"][metric] = by_metric
    corrected = simultaneous(np.column_stack(refs), np.column_stack(challengers))
    for stats, adjusted in zip(tests, corrected["p_max"], strict=True):
        stats["p_max"] = adjusted
    result["case_order"] = list(CASES)
    result["seeds"] = list(SEEDS)
    return result


def run(folder):
    before = sources()
    table = folder / "blend.csv"
    with table.open("x") as stream, ProcessPoolExecutor(max_workers=3) as workers:
        writer = csv.writer(stream)
        writer.writerow(["seed", "case", "method", *ten_trial.METRICS])
        for rows in workers.map(measure, SEEDS):
            writer.writerows(rows)
    data = report(table)
    if before != data["code"]:
        raise ValueError("Follow-up solver changed")
    with (folder / "blend.json").open("x") as stream:
        json.dump(data, stream, indent=2, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    run(Path(sys.argv[1]))
