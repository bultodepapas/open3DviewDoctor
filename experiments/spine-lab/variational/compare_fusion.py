"""Select and confirm a cross-sectional estimator against frozen synthetic comparisons."""

import csv
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import compare_cross as base
import fusion
import fusion_parent
import fusion_phantom
import numpy as np
from compare_gray import HERE
from fusion_trial import evaluate as measures
from paired_stats import summarize
from simultaneous import simultaneous

from trasluz.core.hashing import sha256_file

DEV, TEST = fusion_parent.DEV, fusion_parent.TEST
SIGNAL = base.SIGNAL + fusion_phantom.SIGNAL
NULL = base.NULL + fusion_phantom.NULL
PRIMARY = ("plane", "mae", "reverse")
KEYS = (*PRIMARY, "tail", "harm", "coverage")
FILES = (
    "fusion.py",
    "fusion_geometry.py",
    "fusion_trial.py",
    "fusion_phantom.py",
    "compare_fusion.py",
    "fusion_sites.py",
)
REFERENCES = ("fifteen", "repeat", "twin", "ablation")


def sources():
    return {**fusion_parent.sources(), **{k: sha256_file(HERE / k) for k in FILES}}


def arms(choice):
    return (*REFERENCES, choice) if choice else ("fifteen", "repeat", "twin", *fusion.RULES)


def evaluate(args):
    cache, seed, choice = args
    return list(measures(cache, seed, arms(choice), NULL, held=choice is not None))


def checked(rows, choice=None):
    methods = arms(choice)
    keys = KEYS if choice else KEYS[:-1]
    cases = SIGNAL + NULL if choice else base.SIGNAL + base.NULL
    seeds = TEST if choice else DEV
    index = {(int(r["seed"]), r["case"], r["method"]): r for r in rows}
    expected = {(s, c, m) for s in seeds for c in cases for m in methods}
    if set(index) != expected or len(rows) != len(expected):
        raise ValueError("Incomplete trial")
    for (_, c, m), r in index.items():
        peak, move, margin = (float(r[k]) for k in ("peak", "moved", "margin"))
        if not (0 <= peak <= fusion.CAP + 1e-9 and 0 <= move <= 1 and 0.60 <= margin <= 1 + 1e-9):
            raise ValueError("Invalid bounds")
        if m == "fifteen" and (peak or move):
            raise ValueError("Parent moved")
        if c in NULL:
            if any(r[k] != "" for k in KEYS):
                raise ValueError("Control has no contour")
        else:
            if not choice and r["coverage"] != "":
                raise ValueError("Unexpected development measure")
            values = np.array([float(r[k]) for k in keys])
            if (
                not np.isfinite(values).all()
                or np.any(values < 0)
                or (m == "fifteen" and float(r["harm"]))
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
    for m in fusion.RULES:
        if (
            quiet(index, m)
            and all(mean(m, k) < mean("fifteen", k) for k in (*PRIMARY, "tail"))
            and mean(m, "harm") <= 0.90 * mean("repeat", "harm")
        ):
            scores[m] = sum(
                mean(m, k) * a
                for k, a in zip(KEYS[:-1], (0.65, 0.35, 0.20, 0.20, 0.12), strict=True)
            )
    if not scores:
        raise ValueError("Development rejected")
    return {"method": min(scores, key=scores.get), "scores": scores}


def validate(rows, method):
    if method not in fusion.RULES:
        raise ValueError("Unknown rule")
    index = checked(rows, method)
    if not quiet(index, method):
        raise ValueError("Motion on a negative control")
    stats = {}
    for key in KEYS:
        start = "repeat" if key == "harm" else "fifteen"
        stats[key] = summarize(matrix(index, start, key), matrix(index, method, key))
    test = simultaneous(
        *(
            np.column_stack([matrix(index, m, k).mean(1) for k in PRIMARY])
            for m in ("fifteen", method)
        )
    )
    if not (
        all(stats[k]["ci95_pct"][0] > 0 for k in PRIMARY)
        and max(test["p_max"]) < 0.05
        and stats["tail"]["reduction_pct"] > 0
        and stats["harm"]["reduction_pct"] > 0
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


def run(cache, folder, stage="both"):
    if stage not in ("both", "development", "validation"):
        raise ValueError("Unknown experiment")
    if stage != "validation":
        folder.mkdir(mode=0o700)
    code = sources()
    sections = sha256_file(HERE.parent / "review/pack.py")
    method = None
    for name, seeds in (("development", DEV), ("validation", TEST)):
        if name == "development" and stage == "validation":
            receipt = proof(folder)
            if receipt != json.loads((folder / "development.json").read_bytes()):
                raise ValueError("Development changed")
            method = receipt["method"]
            continue
        if name == "validation" and stage == "development":
            return
        with (
            (folder / (name + ".csv")).open("x") as stream,
            ProcessPoolExecutor(max_workers=4) as pool,
        ):
            writer = None
            for rows in pool.map(evaluate, [(cache, s, method) for s in seeds]):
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
    run(Path(sys.argv[1]), Path(sys.argv[2]), *sys.argv[3:])
