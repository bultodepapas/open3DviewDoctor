"""Paired synthetic comparison against A3, with a separate geometry challenge."""

import csv
import json
import sys
from pathlib import Path
from statistics import fmean

import gray_phantom
import guard_gray
import numpy as np
import probe_cases
from benchmark_shell import acquisitions, shape
from compare_gray import HERE
from conditional import CAP, METHODS, Conditional, path_margins
from elastic import BOUND
from gray_fit import Trial
from stress_gray import controls

from trasluz.core.hashing import sha256_file
from trasluz.mesh import TriangleMesh

DEVELOP = tuple(range(1211, 1215))
TEST = tuple(range(1431, 1439))
SIGNAL = gray_phantom.SIGNAL
NULL = guard_gray.CONTROLS
EXTRA = ("oblique", "competing", "null")
CANDIDATES = ("A3", "rank", "rank-short")
FILES = ("conditional.py", "compare_conditional.py", "probe_cases.py")


def sources():
    return {**guard_gray.sources(), **{name: sha256_file(HERE / name) for name in FILES}}


def worst(values, weights, fraction=0.05):
    """Area mean on the largest values, counting exactly the requested area mass."""
    order = np.argsort(values)[::-1]
    w = weights[order]
    mass = fraction * weights.sum()
    take = np.clip(mass - (np.cumsum(w) - w), 0, w)
    return float(values[order] @ take / mass)


def quadrature(mesh):
    """Symmetric three-point rule at the same barycentric sites on all candidates."""
    v = mesh.points[mesh.triangles]
    return ((v + v.mean(axis=1, keepdims=True)) / 2).reshape(-1, 3)


def measure(seed, key, module, pairs, origin):
    from guard_gray import Guarded, conservative

    views = list(acquisitions(pairs))
    prepared = [conservative(v) for v in views]
    fixed = np.zeros(len(origin.points), bool)
    first = Trial(origin, views, fixed).previous()
    delta, allowed, votes = Guarded(origin, prepared, fixed).edit(first)
    before = TriangleMesh(first.points + delta, first.triangles)
    state = Conditional(origin, first, before, votes, allowed, prepared)
    weights = np.repeat(np.linalg.norm(origin.area_vectors(), axis=1) / 3, 3)
    baseline = np.abs(module.distance(seed, quadrature(before)))
    for method in METHODS:
        prop = state.propose(method)
        move = np.linalg.norm(prop.step, axis=1)
        after = TriangleMesh(before.points + prop.step, before.triangles)
        total = np.linalg.norm(after.points - origin.points, axis=1)
        margin = path_margins((origin, first, before), before, prop.step)
        if (
            (prop.allowed & ~allowed).any()
            or prop.step[~prop.allowed].any()
            or np.any(move > CAP + 1e-9)
            or np.any(total > BOUND)
            or not np.all(margin >= 0.6)
        ):
            raise ValueError("Unsafe synthetic proposal")
        row = {
            "seed": seed,
            "condition": key,
            "method": method,
            "moved": float(np.mean(move > 1e-6)),
            "peak": float(move.max()),
            "total": float(total.max()),
            "margin": float(margin.min()),
        }
        if key in NULL + ("null",):
            # No ground-truth boundary exists in a negative control.
            yield dict(row, mae="", p95="", harm="", gain="")
            continue
        err = np.abs(module.distance(seed, quadrature(after)))
        order = np.argsort(err)
        p95 = err[order[np.searchsorted(np.cumsum(weights[order]), 0.95 * weights.sum())]]
        yield dict(
            row,
            mae=float(np.average(err, weights=weights)),
            p95=float(p95),
            harm=worst(np.maximum(err - baseline, 0), weights),
            gain=worst(np.maximum(baseline - err, 0), weights),
        )


def evaluate(seed, extra):
    origin = shape(*gray_phantom.label_map(seed))
    for k, pairs in (gray_phantom.scenarios(seed) | controls(seed)).items():
        yield from measure(seed, k, gray_phantom, pairs, origin)
    if extra:
        origin = shape(*probe_cases.label_map(seed))
        for k, pairs in probe_cases.scenarios(seed).items():
            yield from measure(seed, k, probe_cases, pairs, origin)


def summary(rows, extra):
    seeds = TEST if extra else DEVELOP
    signal = SIGNAL + EXTRA[:2] if extra else SIGNAL
    keys = signal + NULL + (("null",) if extra else ())
    expected = {(i, k, m) for i in seeds for k in keys for m in METHODS}
    actual = {(int(r["seed"]), r["condition"], r["method"]) for r in rows}
    if actual != expected or len(rows) != len(expected):
        raise ValueError("Unmatched synthetic trial rows")
    scores = {}
    for method in METHODS:
        arm = [r for r in rows if r["method"] == method]
        paired = [r for r in arm if r["condition"] in signal]
        if not all(
            0 <= float(r["moved"]) <= 1
            and 0 <= float(r["peak"]) <= CAP + 1e-9
            and 0 <= float(r["total"]) <= BOUND
            and 0.6 <= float(r["margin"]) <= 1 + 1e-9
            for r in arm
        ) or not all(
            0 <= float(r[k]) < np.inf for r in paired for k in ("mae", "p95", "harm", "gain")
        ):
            raise ValueError("Invalid statistics")
        score = fmean(
            float(r["mae"]) + 0.2 * float(r["p95"]) + 0.08 * float(r["harm"]) for r in paired
        )
        scores[method] = {
            "score": score,
            "passed": all(
                float(r["moved"]) <= (0 if r["condition"] in ("ramp", "flat") else 0.005)
                for r in arm
                if r["condition"] not in signal
            ),
            "means": {
                k: fmean(float(r["mae"]) for r in paired if r["condition"] == k) for k in signal
            },
        }
    return scores


def select(rows):
    scores = summary(rows, False)
    return min((m for m in CANDIDATES if scores[m]["passed"]), key=lambda m: scores[m]["score"])


def accepted(method, rows):
    scores = summary(rows, True)
    chosen = scores[method]

    # Never switch arms on validation. Require a lower aggregate loss and
    # lower mean error on both the original and the independent families.
    def mean(m, keys):
        return fmean(scores[m]["means"][k] for k in keys)

    return (
        method != "A3"
        and chosen["passed"]
        and chosen["score"] < scores["A3"]["score"]
        and all(mean(method, keys) < mean("A3", keys) for keys in (SIGNAL, EXTRA[:2]))
    )


def verify(folder):
    code = sources()
    paths = [folder / (phase + ".csv") for phase in ("development", "validation")]
    rows = []
    for path in paths:
        with path.open() as file:
            rows.append(list(csv.DictReader(file)))
    method = select(rows[0])
    if not accepted(method, rows[1]) or json.loads((folder / "choice.json").read_bytes()) != {
        "method": method,
        "code": code,
        "development": sha256_file(paths[0]),
    }:
        raise ValueError("Unverified method or failed validation")
    if sha256_file(paths[1]) != (folder / "validation.sha256").read_text().strip():
        raise ValueError("Stale validation")
    return method


def run(folder):
    code = sources()
    folder.mkdir(mode=0o700)
    for phase, seeds in (("development", DEVELOP), ("validation", TEST)):
        path = folder / (phase + ".csv")
        rows = []
        with path.open("x") as file:
            writer = None
            for seed in seeds:
                for row in evaluate(seed, phase == "validation"):
                    if writer is None:
                        writer = csv.DictWriter(file, fieldnames=list(row), lineterminator="\n")
                        writer.writeheader()
                    writer.writerow(row)
                    rows.append(row)
                file.flush()
                print(phase, seed, flush=True)
        if code != sources():
            raise ValueError("Changed experiment")
        if phase == "development":
            method = select(rows)
            (folder / "choice.json").write_text(
                json.dumps(
                    {"method": method, "code": code, "development": sha256_file(path)}, indent=2
                )
                + "\n"
            )
            print("Frozen", method, flush=True)
            if method == "A3":
                return
        elif accepted(method, rows):
            (folder / "validation.sha256").write_text(sha256_file(path) + "\n")
            print("Accepted", verify(folder))
        else:
            print("Rejected", method)


if __name__ == "__main__":
    run(Path(sys.argv[1]))
