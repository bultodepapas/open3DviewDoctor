"""Freeze the two-scale rule before scoring new seeds and the warped shape."""

import csv
import json
import sys
from pathlib import Path
from statistics import fmean

import compare_branches
import edge_cases
import gray_phantom
import numpy as np
import probe_cases
import validate_mixed
import weak_cases
from benchmark_shell import shape
from compare_gray import HERE
from elastic import BOUND
from paired_stats import summarize
from reverse_check import boundary
from stress_gray import controls
from weak_surface import ARMS, CAP
from weak_trial import NEGATIVE, measure

from trasluz.core.hashing import sha256_file

DEV = tuple(range(2501, 2505))
TEST = tuple(range(2701, 2713))
PRIMARY = ("weak", "magnitude")
REPLICA = ("faint", "coils")
SIGNAL = validate_mixed.SIGNAL + REPLICA
METRICS = ("mae", "tail", "reverse")
CANDIDATES = ("mixed", "stable", "short")


def sources():
    return {
        **validate_mixed.sources(),
        **{
            k: sha256_file(HERE / k)
            for k in (
                "weak_surface.py",
                "weak_trial.py",
                "compare_weak.py",
                "paired_stats.py",
                "weak_cases.py",
            )
        },
    }


def evaluate(seed, held):
    modules = (gray_phantom, probe_cases, edge_cases)
    if held:
        modules += (weak_cases,)
    for module in modules:
        origin = shape(*module.label_map(seed))
        truth = boundary(lambda x, seed=seed, module=module: module.distance(seed, x))
        scenes = module.scenarios(seed)
        if module is gray_phantom:
            scenes.update(controls(seed))
            scenes["drift"] = validate_mixed.drift(seed, scenes["clean"])
            reflected, pairs = compare_branches.mirrored(seed, scenes["clean"])
            yield from measure(seed, "mirror", module, shape(*reflected), pairs, truth)
        for case, pairs in scenes.items():
            yield from measure(seed, case, module, origin, pairs, truth)


def checked(rows, held):
    seeds = TEST if held else DEV
    cases = SIGNAL + NEGATIVE if held else validate_mixed.SIGNAL + validate_mixed.NULL
    expected = {(s, c, m) for s in seeds for c in cases for m in ARMS}
    index = {(int(r["seed"]), r["case"], r["method"]): r for r in rows}
    if len(rows) != len(expected) or set(index) != expected:
        raise ValueError("Incomplete trial")
    for (_, c, m), r in index.items():
        keys = ("peak", "moved", "total", "margin", "spread")
        extra = (*METRICS, "harm")
        if c not in NEGATIVE:
            keys += extra
        elif any(r[k] != "" for k in extra):
            raise ValueError("No interface in control")
        vals = np.array([r[k] for k in keys], dtype=float)
        if (
            not np.isfinite(vals).all()
            or vals.min() < 0
            or vals[0] > (0.12 if m == "short" else CAP) + 1e-9
            or vals[1] > 1
            or vals[2] > BOUND
            or vals[3] < 0.6
            or vals[4] > 0.5
            or (m == "mixed" and vals[0] != 0)
        ):
            raise ValueError("Invalid numeric record")
    return index


def matrix(index, method, cases, key, seeds=TEST):
    return np.array([[float(index[s, c, method][key]) for c in cases] for s in seeds])


def quiet(index, method):
    return all(
        float(r["peak"]) == 0 for (_, c, m), r in index.items() if m == method and c in NEGATIVE
    )


def choose(rows):
    index = checked(rows, False)

    def score(method):
        return fmean(
            float(r["mae"])
            + 0.20 * float(r["tail"])
            + 0.20 * float(r["reverse"])
            + 0.08 * float(r["harm"])
            for (_, c, m), r in index.items()
            if c in PRIMARY and m == method
        )

    scores = {m: score(m) for m in ARMS if quiet(index, m)}
    winner = min((m for m in CANDIDATES if m in scores), key=scores.get)
    if winner == "mixed":
        raise ValueError("No eligible improvement")
    return {"method": winner, "scores": scores}


def comparison(index, method, cases, metric):
    return summarize(*(matrix(index, m, cases, metric) for m in ("mixed", method)))


def validate(rows, method):
    index = checked(rows, True)
    if method not in CANDIDATES[1:] or not quiet(index, method):
        raise ValueError("Failed control")
    groups = {"primary": PRIMARY, "replication": REPLICA, "all": SIGNAL}
    stats = {
        k: {metric: comparison(index, method, cases, metric) for metric in METRICS}
        for k, cases in groups.items()
    }
    main = stats["primary"]["mae"]
    if not (
        main["p_sign"] < 0.05
        and main["ci95_pct"][0] > 0
        and all(stats[g][metric]["reduction_pct"] > 0 for g in groups for metric in METRICS)
        and all(
            matrix(index, method, (c,), "mae").mean() < matrix(index, "mixed", (c,), "mae").mean()
            for c in PRIMARY + REPLICA
        )
    ):
        raise ValueError("Rejected held-out pass")
    return stats


def proof(folder, held, code, choice=None):
    path = folder / ("validation.csv" if held else "development.csv")
    with path.open() as stream:
        rows = list(csv.DictReader(stream))
    common = {"table": sha256_file(path), "code": code}
    if held:
        return {
            **common,
            "choice": sha256_file(folder / "development.json"),
            "method": choice,
            "stats": validate(rows, choice),
        }
    return {**common, **choose(rows)}


def verify(folder):
    code = sources()
    dev = proof(folder, False, code)
    if dev != json.loads((folder / "development.json").read_bytes()):
        raise ValueError("Changed development run")
    test = proof(folder, True, code, dev["method"])
    if test != json.loads((folder / "validation.json").read_bytes()):
        raise ValueError("Changed validation run")
    return dev["method"]


def run(folder):
    folder.mkdir(mode=0o700)
    code = sources()
    choice = None
    for held, name, seeds in ((False, "development", DEV), (True, "validation", TEST)):
        with (folder / (name + ".csv")).open("x") as stream:
            writer = None
            for seed in seeds:
                for row in evaluate(seed, held):
                    if writer is None:
                        writer = csv.DictWriter(stream, fieldnames=list(row), lineterminator="\n")
                        writer.writeheader()
                    writer.writerow(row)
                stream.flush()
                print(name, seed, flush=True)
        if code != sources():
            raise ValueError("Source changed")
        result = proof(folder, held, code, choice)
        (folder / (name + ".json")).write_text(json.dumps(result, indent=2) + "\n")
        choice = result["method"]
        print(name, choice, flush=True)
    print("Verified", verify(folder))


if __name__ == "__main__":
    run(Path(sys.argv[1]))
