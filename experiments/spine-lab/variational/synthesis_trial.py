"""Simulated confirmation of a frozen recipe. No parameter changes or refits."""

import csv
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import synthesis_challenge as challenge
import synthesis_fit as fit
import synthesis_model as model
import synthesis_select as selection
import synthesis_variant
import ten_blend
import ten_core
import ten_scenes
import ten_trial
from paired_stats import summarize
from simultaneous import simultaneous

from trasluz.core.hashing import sha256_file

SUITES = {
    "replay": (tuple(range(13501, 13513)), ten_blend.CASES),
    "challenge": (tuple(range(13801, 13813)), challenge.CASES),
}
METHODS = ("fusion", "mixture", "tensor", "average", "adaptive", "cubic", "synthesis")
METRICS = (*ten_trial.METRICS, "low", "high")


def signatures(folder):
    return {
        "recipe": sha256_file(folder / "recipe.json"),
        "code": sha256_file(Path(__file__)),
        "challenge": sha256_file(Path(challenge.__file__)),
    }


def estimates(p, spec):
    c = ten_blend.candidates(p)
    return {**c, "cubic": synthesis_variant.solve(p, c), "synthesis": model.estimate(p, c, spec)}


def measure(args):
    label, seed, spec = args
    rows = []
    for case in SUITES[label][1]:
        if label == "challenge":
            ref, others, actual, target = challenge.scene(seed, case)
            p = ten_core.prepare(ref, others)
            masked = ten_core.prepare(ten_trial.erase(ref, 4), others, hidden=(4,))
        else:
            p, masked, actual, target = fit.problems(seed, case)
        full = estimates(p, spec)
        hidden = estimates(masked, spec)
        diagonal = np.linalg.norm(p.spacing * np.array(actual.shape))
        pairs = [(full[k], masked.project(hidden[k])[4]) for k in METHODS]
        shifted = [ten_trial.surface(actual + t, p.spacing) for t in (0.1, -0.1)]
        if not all(len(surface) for surface in shifted):
            raise ValueError("Empty sensitivity target")
        for k, values in zip(METHODS, selection.metrics(p, actual, target, pairs), strict=True):
            extra = [
                ten_trial.shape_errors(
                    surface, ten_trial.surface(full[k] + t, p.spacing), diagonal
                )[0]
                for surface, t in zip(shifted, (0.1, -0.1), strict=True)
            ]
            rows.append([label, seed, case, k, *values, *extra])
    return rows


def controls(seed, spec):
    rows = []
    for case in ten_scenes.CONTROLS:
        ref, others, _, _ = ten_scenes.scene(seed, case)
        p = ten_core.prepare(ref, others)
        for name, x in estimates(p, spec).items():
            if not np.isfinite(x).all():
                raise ValueError("Nonfinite control")
            rows.append([seed, case, name, len(ten_trial.surface(x, p.spacing))])
    return rows


def summarize_suite(rows, seeds, cases):
    data = {}
    tests = []
    left, right = [], []
    for key in METRICS:
        scores = {
            m: np.array([[float(rows[s, c, m][key]) for c in cases] for s in seeds])
            for m in METHODS
        }
        if any(not np.all(np.isfinite(x) & (x >= 0)) for x in scores.values()):
            raise ValueError("Invalid simulated errors")
        comparisons = {}
        for m in METHODS[:-1]:
            stats = summarize(scores[m], scores["synthesis"])
            comparisons[m] = stats
            left.append(scores[m].mean(1))
            right.append(scores["synthesis"].mean(1))
            tests.append(stats)
        data[key] = {
            "against": comparisons,
            "means": {m: v.mean(0).tolist() for m, v in scores.items()},
        }
    adjusted = simultaneous(np.column_stack(left), np.column_stack(right))
    for stats, value in zip(tests, adjusted["p_max"], strict=True):
        stats["p_max"] = value
    return {"cases": list(cases), "seeds": list(seeds), "metrics": data}


def proof(folder):
    model.load(folder)
    main = folder / "scores.csv"
    null = folder / "controls.csv"
    with main.open() as stream:
        rows = list(csv.DictReader(stream))
    with null.open() as stream:
        controls = list(csv.DictReader(stream))
    experiments = {}
    for label, (seeds, cases) in SUITES.items():
        data = {(int(r["seed"]), r["case"], r["method"]): r for r in rows if r["suite"] == label}
        if set(data) != {(s, c, m) for s in seeds for c in cases for m in METHODS}:
            raise ValueError("Missing confirmation data")
        experiments[label] = summarize_suite(data, seeds, cases)
    expected = {
        (s, c, m) for s in SUITES["replay"][0] for c in ten_scenes.CONTROLS for m in METHODS
    }
    if (
        len(rows) != sum(len(s) * len(c) * len(METHODS) for s, c in SUITES.values())
        or len(controls) != len(expected)
        or {(int(r["seed"]), r["case"], r["method"]) for r in controls} != expected
        or any(int(r["crossings"]) != 0 for r in controls)
    ):
        raise ValueError("Unexpected rows or false crossings")
    return {
        **signatures(folder),
        "scores": sha256_file(main),
        "controls": sha256_file(null),
        "suites": experiments,
        "controls_per_method": len(expected) // len(METHODS),
    }


def verify(folder=model.FOLDER):
    report = proof(folder)
    if report != json.loads((folder / "validation.json").read_bytes()):
        raise ValueError("Stale confirmation")
    return report


def run(folder):
    spec = model.load(folder)
    stamp = signatures(folder)
    tasks = [(k, s, spec) for k, (seeds, _) in SUITES.items() for s in seeds]
    with (folder / "scores.csv").open("x") as f, ProcessPoolExecutor(max_workers=3) as pool:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(("suite", "seed", "case", "method", *METRICS))
        for rows in pool.map(measure, tasks):
            writer.writerows(rows)
            f.flush()
    with (folder / "controls.csv").open("x") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(("seed", "case", "method", "crossings"))
        for seed in SUITES["replay"][0]:
            writer.writerows(controls(seed, spec))
    data = proof(folder)
    if stamp != signatures(folder):
        raise ValueError("Confirmation changed")
    with (folder / "validation.json").open("x") as f:
        json.dump(data, f, allow_nan=False, indent=2)
        f.write("\n")
    verify(folder)
    print("Confirmed both suites")


if __name__ == "__main__":
    run(Path(sys.argv[1]))
