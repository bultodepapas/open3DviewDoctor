"""Select on synthetic development images and test new native-plane margin fits."""

import csv
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import compare_patch as base
import margins
import numpy as np
from compare_conditional import quadrature, worst
from compare_gray import HERE
from conditional import path_margins
from elastic import BOUND, Evidence
from margin_score import score
from margin_trial import baseline, inputs
from paired_stats import summarize
from simultaneous import simultaneous
from unanimous import correct

from trasluz.core.hashing import sha256_file
from trasluz.mesh import TriangleMesh
from trasluz.mesh.distance import distance_to_surface

DEV = tuple(range(4601, 4605))
TEST = tuple(range(4851, 4863))
SIGNAL = base.SIGNAL + ("rim", "fuzzy")
NULL = base.NULL + ("drift_only",)
PRIMARY = ("plane", "mae", "reverse")
KEYS = (*PRIMARY, "tail", "harm")
FILES = (
    "band_cases.py",
    "margin_reader.py",
    "margin_score.py",
    "margin_trial.py",
    "margins.py",
    "compare_margin.py",
)
REFERENCES = ("eleven", "reuse", "box")


def sources():
    return {**base.sources(), **{k: sha256_file(HERE / k) for k in FILES}}


def evaluate(args):
    seed, choice = args
    rows = []
    for module, c, truth, origin, pairs in inputs(seed, held=choice is not None):
        refs, views, blocked, previous, admitted = baseline(origin, pairs)
        before = refs[-1]
        images = [v.image for v in views]
        raw, dual = margins.sample(refs, views, blocked)
        area = np.repeat(np.linalg.norm(origin.area_vectors(), axis=1) / 3, 3)

        def field(x, mod=module):
            return mod.distance(seed, x)

        if c not in NULL:
            start = np.abs(field(quadrature(before)))
            parent_scores = (
                score(before, images, field),
                float(distance_to_surface(truth, before).mean()),
            )

        for method in (*REFERENCES, choice) if choice else margins.ARMS:
            if method == "eleven":
                step = np.zeros_like(before.points)
            elif method == "reuse":
                step = correct(refs, [Evidence(*v) for v in previous], admitted, blocked).step
            else:
                edit = margins.edit(refs, raw, method, blocked, dual)
                step = edit.step
                margins.verify(refs, edit, step)
            mesh = TriangleMesh(before.points + step, before.triangles)
            move = np.linalg.norm(step, axis=1)
            margin = path_margins(refs, before, step).min()
            if not margin >= 0.6 or not np.all(
                np.linalg.norm(mesh.points - origin.points, axis=1) <= BOUND
            ):
                raise ValueError("Geometry limits")
            row = {
                "seed": seed,
                "case": c,
                "method": method,
                "peak": float(move.max()),
                "moved": float(np.mean(move > 1e-6)),
                "margin": float(margin),
            }
            if c in NULL:
                rows.append({**row, **dict.fromkeys(KEYS, "")})
                continue
            if not move.any():
                plane, back = parent_scores
                e = start
            else:
                plane = score(mesh, images, field)
                back = float(distance_to_surface(truth, mesh).mean())
                e = np.abs(field(quadrature(mesh)))
            rows.append(
                dict(
                    row,
                    plane=plane,
                    reverse=back,
                    mae=float(np.average(e, weights=area)),
                    tail=worst(e, area),
                    harm=worst(np.maximum(e - start, 0), area),
                )
            )
    return rows


def checked(rows, choice=None):
    arms = (*REFERENCES, choice) if choice else margins.ARMS
    cases = SIGNAL + NULL if choice else base.SIGNAL + base.NULL
    seeds = TEST if choice else DEV
    index = {(int(r["seed"]), r["case"], r["method"]): r for r in rows}
    expected = {(s, c, m) for s in seeds for c in cases for m in arms}
    if set(index) != expected or len(rows) != len(expected):
        raise ValueError("Incomplete trial")
    for (_, c, m), r in index.items():
        peak, move, margin = (float(r[k]) for k in ("peak", "moved", "margin"))
        if not (0 <= peak <= margins.CAP + 1e-9 and 0 <= move <= 1 and 0.60 <= margin <= 1 + 1e-9):
            raise ValueError("Invalid bounds")
        if m == "eleven" and (peak or move):
            raise ValueError("Parent moved")
        if c in NULL:
            if any(r[k] != "" for k in KEYS):
                raise ValueError("Control has no contour")
        else:
            values = np.array([float(r[k]) for k in KEYS])
            if (
                not np.isfinite(values).all()
                or np.any(values < 0)
                or (m == "eleven" and values[-1])
            ):
                raise ValueError("Invalid measurements")
    return index


def quiet(index, m):
    return all(
        float(r["peak"]) == 0 and float(r["moved"]) == 0
        for (_, c, v), r in index.items()
        if c in NULL and v == m
    )


def matrix(index, method, key, cases=SIGNAL, seeds=TEST):
    return base.matrix(index, method, key, cases, seeds)


def select(rows):
    index = checked(rows)

    def mean(m, k):
        return float(matrix(index, m, k, base.SIGNAL, DEV).mean())

    scores = {}
    for m in margins.RULES:
        if (
            quiet(index, m)
            and all(mean(m, k) < mean("eleven", k) for k in (*PRIMARY, "tail"))
            and mean(m, "harm") < mean("reuse", "harm")
        ):
            scores[m] = sum(
                mean(m, k) * a for k, a in zip(KEYS, (0.65, 0.35, 0.20, 0.20, 0.16), strict=True)
            )
    if not scores:
        raise ValueError("Development rejected")
    return {"method": min(scores, key=scores.get), "scores": scores}


def validate(rows, method):
    if method not in margins.RULES:
        raise ValueError("Unknown rule")
    index = checked(rows, method)
    if not quiet(index, method):
        raise ValueError("Motion on a negative control")
    stats = {}
    for key in KEYS:
        start = "reuse" if key == "harm" else "eleven"
        stats[key] = summarize(matrix(index, start, key), matrix(index, method, key))
    test = simultaneous(
        *(
            np.column_stack([matrix(index, m, k).mean(1) for k in PRIMARY])
            for m in ("eleven", method)
        )
    )
    if not (
        all(stats[k]["ci95_pct"][0] > 0 for k in PRIMARY)
        and max(test["p_max"]) < 0.05
        and stats["tail"]["reduction_pct"] > 0
    ):
        raise ValueError("Confirmation failed")
    return {"stats": stats, "primary": list(PRIMARY), "joint": test}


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
    return {
        "sections": sha256_file(HERE.parent / "review/pack.py"),
        "code": sources(),
        "table": sha256_file(path),
        **content,
    }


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
    sections = sha256_file(HERE.parent / "review/pack.py")
    method = None
    for name, seeds in (("development", DEV), ("validation", TEST)):
        with (
            (folder / (name + ".csv")).open("x") as stream,
            ProcessPoolExecutor(max_workers=3) as pool,
        ):
            writer = None
            for rows in pool.map(evaluate, [(s, method) for s in seeds]):
                if writer is None:
                    writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
                    writer.writeheader()
                writer.writerows(rows)
                stream.flush()
                print(name, rows[0]["seed"], flush=True)
        if code != sources() or sections != sha256_file(HERE.parent / "review/pack.py"):
            raise ValueError("Changed code")
        receipt = proof(folder, method)
        (folder / (name + ".json")).write_text(json.dumps(receipt, indent=2) + "\n")
        method = receipt["method"]
        print("Selected", method, flush=True)
    print("Verified", verify(folder))


if __name__ == "__main__":
    run(Path(sys.argv[1]))
