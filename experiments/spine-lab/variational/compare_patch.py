"""Lock a neighbourhood risk rule on development seeds, then confirm on a fresh cohort."""

import csv
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import compare_unanimous as base
import numpy as np
from compare_conditional import quadrature, worst
from compare_gray import HERE
from conditional import path_margins
from elastic import BOUND
from paired_stats import summarize
from patch_risk import ARMS, CAP, RULES, Patch
from patch_risk import verify as check_delta
from patch_trial import rebuild, scenes
from simultaneous import simultaneous

from trasluz.core.hashing import sha256_file
from trasluz.mesh import TriangleMesh
from trasluz.mesh.distance import distance_to_surface

DEV = tuple(range(4001, 4007))
TEST = tuple(range(4251, 4267))
EXTRA = ("tilt", "blur")
SIGNAL = base.SIGNAL + EXTRA
NULL = base.NULL + ("carrier",)
PRIMARY = ("mae", "tail", "harm8")
KEYS = (*PRIMARY, "reverse", "harm10")
FILES = ("tilt_cases.py", "simultaneous.py", "patch_risk.py", "patch_trial.py", "compare_patch.py")


def sources():
    return {**base.sources(), **{k: sha256_file(HERE / k) for k in FILES}}


def evaluate(args):
    seed, method = args
    rows = []
    for module, c, truth, origin, pairs in scenes(seed, held=method is not None):
        refs, raw, admitted, use, protected = rebuild(origin, pairs)
        current = refs[-1]
        state = Patch(refs, raw, admitted, use, protected)
        weights = np.repeat(np.linalg.norm(origin.area_vectors(), axis=1) / 3, 3)

        def error(mesh, m=module):
            return np.abs(m.distance(seed, quadrature(mesh)))

        if c not in NULL:
            eight, ten = (error(mesh) for mesh in refs[-2:])
        for m in ("ten", "repeat", method) if method is not None else ARMS:
            if m == "ten":
                step = np.zeros_like(current.points)
                rollback = 0.0
            else:
                edit = state.edit(m)
                step = edit.step
                check_delta(state, edit, step)
                rollback = float(edit.rollback.mean())
            after = TriangleMesh(current.points + step, current.triangles)
            move = np.linalg.norm(step, axis=1)
            margin = path_margins(refs, current, step).min()
            if not margin >= 0.6 or not np.all(
                np.linalg.norm(after.points - origin.points, axis=1) <= BOUND
            ):
                raise ValueError("Invalid geometry")
            row = {
                "seed": seed,
                "case": c,
                "method": m,
                "peak": float(move.max()),
                "moved": float((move > 1e-6).mean()),
                "rollback": rollback,
                "margin": float(margin),
            }
            if c in NULL:
                rows.append({**row, **dict.fromkeys(KEYS, "")})
                continue
            e = ten if m == "ten" else error(after)
            rows.append(
                dict(
                    row,
                    mae=float(np.average(e, weights=weights)),
                    tail=worst(e, weights),
                    harm8=worst(np.maximum(0, e - eight), weights),
                    reverse=float(distance_to_surface(truth, after).mean()),
                    harm10=worst(np.maximum(0, e - ten), weights),
                )
            )
    return rows


def checked(rows, method=None):
    held = method is not None
    arms = ("ten", "repeat", method) if held else ARMS
    cases = SIGNAL + NULL if held else base.SIGNAL + base.NULL
    seeds = TEST if held else DEV
    index = {(int(r["seed"]), r["case"], r["method"]): r for r in rows}
    expect = {(s, c, m) for s in seeds for c in cases for m in arms}
    if len(rows) != len(expect) or set(index) != expect:
        raise ValueError("Incomplete trial")
    for (_, c, m), r in index.items():
        a, b, d, f = (float(r[k]) for k in ("peak", "moved", "rollback", "margin"))
        if not (0 <= a <= CAP + 1e-9 and 0 <= b <= 1 and 0 <= d <= 1 and 0.6 <= f <= 1.00000001):
            raise ValueError("Invalid geometry metrics")
        if (m == "ten" or c in NULL) and (a != 0 or b != 0 or d != 0):
            raise ValueError("Unexpected motion")
        if c in NULL:
            if any(r[k] != "" for k in KEYS):
                raise ValueError("No control surface")
        else:
            metrics = np.array([float(r[k]) for k in KEYS])
            if (
                not np.isfinite(metrics).all()
                or metrics.min() < 0
                or (m == "ten" and float(r["harm10"]) != 0)
            ):
                raise ValueError("Invalid residual")
    return index


def matrix(index, method, key, cases=SIGNAL, seeds=TEST):
    return base.weak.matrix(index, method, cases, key, seeds)


def select(rows):
    index = checked(rows)

    def mean(m, k, cases=base.SIGNAL):
        return float(matrix(index, m, k, cases, DEV).mean())

    scores = {}
    for m in RULES:
        if (
            all(mean(m, k) < mean("ten", k) for k in (*PRIMARY, "reverse"))
            and mean(m, "harm10") < mean("repeat", "harm10")
            and mean(m, "harm10", ("near",)) <= 0.012
        ):
            scores[m] = sum(
                mean(m, k) * a for k, a in zip(KEYS, (1.0, 0.2, 0.25, 0.25, 0.12), strict=True)
            )
    if not scores:
        raise ValueError("Development rejected")
    return {"method": min(scores, key=scores.get), "scores": scores}


def validate(rows, method):
    if method not in RULES:
        raise ValueError("Unknown selection")
    index = checked(rows, method)

    def pair(key, original):
        return summarize(*(matrix(index, m, key) for m in (original, method)))

    stats = {k: pair(k, "ten" if k != "harm10" else "repeat") for k in KEYS}
    test = simultaneous(
        *(np.column_stack([matrix(index, m, k).mean(1) for k in PRIMARY]) for m in ("ten", method))
    )
    if (
        not all(stats[k]["ci95_pct"][0] > 0 for k in PRIMARY)
        or max(test["p_max"]) >= 0.05
        or not all(stats[k]["reduction_pct"] > 0 for k in KEYS)
    ):
        raise ValueError("Final trial rejected")
    return {"stats": stats, "metrics": list(PRIMARY), "joint": test}


def read(path):
    with path.open() as f:
        return list(csv.DictReader(f))


def proof(folder, method=None):
    name = "validation" if method else "development"
    path = folder / (name + ".csv")
    rows = read(path)
    content = (
        select(rows)
        if method is None
        else {
            "choice": sha256_file(folder / "development.json"),
            "method": method,
            **validate(rows, method),
        }
    )
    return {"code": sources(), "table": sha256_file(path), **content}


def verify(folder):
    method = None
    for name in ("development", "validation"):
        receipt = proof(folder, method)
        if receipt != json.loads((folder / (name + ".json")).read_bytes()):
            raise ValueError("Changed trial")
        method = receipt["method"]
    return method


def run(folder):
    folder.mkdir(mode=0o700)
    code = sources()
    method = None
    for name, seeds in (("development", DEV), ("validation", TEST)):
        with (
            (folder / (name + ".csv")).open("x") as stream,
            ProcessPoolExecutor(max_workers=2) as pool,
        ):
            writer = None
            for rows in pool.map(evaluate, [(s, method) for s in seeds]):
                if writer is None:
                    writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
                    writer.writeheader()
                writer.writerows(rows)
                stream.flush()
                print(name, rows[0]["seed"], flush=True)
        if code != sources():
            raise ValueError("Changed code")
        receipt = proof(folder, method)
        (folder / (name + ".json")).write_text(json.dumps(receipt, indent=2) + "\n")
        method = receipt["method"]
        print("Selected", method, flush=True)
    print("Verified", verify(folder))


if __name__ == "__main__":
    run(Path(sys.argv[1]))
