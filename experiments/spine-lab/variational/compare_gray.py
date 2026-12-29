"""Blind paired trials with fixed seed split and a conservative selection rule."""

import csv
import json
import sys
from pathlib import Path
from statistics import fmean

import numpy as np
from benchmark_shell import acquisitions, shape
from elastic import BOUND
from gray_fit import METHODS, Trial
from gray_phantom import NULL, SIGNAL, distance, label_map, scenarios

from trasluz.core.hashing import sha256_file
from trasluz.mesh import TriangleMesh

DEVELOP = (113, 114, 115, 116)
TEST = tuple(range(411, 419))
HERE = Path(__file__).resolve().parent
SOURCES = (
    "gray_fit.py",
    "elastic.py",
    "bayes_gray.py",
    "scale_gray.py",
    "robust_shell.py",
    "compare_gray.py",
    "gray_phantom.py",
    "shell_phantom.py",
    "benchmark_shell.py",
)


def signatures():
    return {k: sha256_file(HERE / k) for k in SOURCES}


def metrics(seed, origin, result, initial, areas):
    centres = result.points[origin.triangles].mean(1)
    error = np.abs(distance(seed, centres))
    indices = error.argsort()
    idx = np.searchsorted(areas[indices].cumsum(), 0.95 * areas.sum())
    move = np.linalg.norm(result.points - origin.points, axis=1)
    facing = np.einsum("ij,ij->i", origin.area_vectors(), result.area_vectors())
    return {
        "mae": float(np.average(error, weights=areas)),
        "p95": float(error[indices[idx]]),
        "worse": float(np.average(error > initial + 0.1, weights=areas)),
        "moved": float(np.mean(move > 1e-6)),
        "flips": int((facing <= 0).sum()),
        "peak": float(move.max()),
    }


def evaluate(seed):
    origin = shape(*label_map(seed))
    area = np.linalg.norm(origin.area_vectors(), axis=1)
    truth = np.abs(distance(seed, origin.points[origin.triangles].mean(1)))
    for key, pairs in scenarios(seed).items():
        trial = Trial(origin, list(acquisitions(pairs)), np.zeros(len(origin.points), bool))
        prior = trial.previous()
        for method in METHODS:
            result = prior
            if method != "prior":
                delta, eligible, _ = trial.proposal(method, prior)
                if np.any(delta[~eligible]) or np.linalg.norm(delta, axis=1).max() > BOUND:
                    raise ValueError("Invalid edit")
                result = TriangleMesh(prior.points + delta, prior.triangles)
            scores = metrics(seed, origin, result, truth, area)
            yield {"seed": seed, "condition": key, "method": method, **scores}


def ranking(rows):
    """Never open test rows for selection. Score equally across matched shapes and stresses."""
    if len(rows) != len(DEVELOP) * len(METHODS) * (len(SIGNAL) + len(NULL)) or {
        (r["seed"], r["condition"], r["method"]) for r in rows
    } != {(i, c, m) for i in DEVELOP for c in SIGNAL + NULL for m in METHODS}:
        raise ValueError("Expected exactly the prespecified development set")
    scores = {}
    for method in METHODS:
        arm = [r for r in rows if r["method"] == method]
        signal = [r for r in arm if r["condition"] in SIGNAL]
        score = fmean(r["mae"] + 0.25 * r["p95"] + 0.4 * r["worse"] for r in signal)
        passed = all(
            r["flips"] == 0
            and r["peak"] <= BOUND
            and (r["condition"] not in ("flat", "ramp") or r["moved"] == 0)
            and (r["condition"] != "noise" or r["moved"] <= 0.005)
            for r in arm
        )
        scores[method] = {"passed": passed, "score": score}
    return scores


def select(rows):
    scores = ranking(rows)
    chosen = min((m for m in METHODS if scores[m]["passed"]), key=lambda m: scores[m]["score"])
    return {"chosen": chosen, "scores": scores, "code": signatures()}


def run(folder):
    folder.mkdir(mode=0o700)
    code = signatures()
    for name, seeds in (("development", DEVELOP), ("test", TEST)):
        rows = []
        with (folder / (name + ".csv")).open("x") as f:
            writer = None
            for seed in seeds:
                for row in evaluate(seed):
                    if writer is None:
                        writer = csv.DictWriter(f, fieldnames=list(row), lineterminator="\n")
                        writer.writeheader()
                    writer.writerow(row)
                    rows.append(row)
                f.flush()
                print("Scored synthetic seed", seed, flush=True)
        if code != signatures():
            raise ValueError("Code changed during experiment")
        if name == "development":
            decision = select(rows)
            (folder / "choice.json").write_text(json.dumps(decision, indent=2) + "\n")
            print("Frozen method", decision["chosen"], flush=True)


if __name__ == "__main__":
    run(Path(sys.argv[1]))
