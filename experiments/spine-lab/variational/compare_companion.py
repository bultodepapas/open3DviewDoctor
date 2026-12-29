"""Select and confirm a local transition model against frozen synthetic comparisons."""

import csv
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import companion
import compare_margin as base
import numpy as np
from companion_trial import evaluate as measures
from compare_gray import HERE
from paired_stats import summarize
from simultaneous import simultaneous

from trasluz.core.hashing import sha256_file

DEV = tuple(range(5311, 5315))
TEST = tuple(range(5551, 5563))
SIGNAL = base.SIGNAL + ("crest", "shadow")
NULL = base.NULL + ("bias_only",)
PRIMARY = ("plane", "mae", "reverse")
KEYS = (*PRIMARY, "tail", "harm", "coverage")
FILES = (
    "offset_scenes.py",
    "section_target.py",
    "profile_fit.py",
    "companion.py",
    "companion_trial.py",
    "compare_companion.py",
)
REFERENCES = ("twelve", "repeat", "ablation")


def sources():
    return {**base.sources(), **{k: sha256_file(HERE / k) for k in FILES}}


def arms(choice):
    return (*REFERENCES, choice) if choice else ("twelve", "repeat", *companion.RULES)


def evaluate(args):
    seed, choice = args
    return list(measures(seed, arms(choice), NULL, held=choice is not None))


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
        if not (
            0 <= peak <= companion.CAP + 1e-9 and 0 <= move <= 1 and 0.60 <= margin <= 1 + 1e-9
        ):
            raise ValueError("Invalid bounds")
        if m == "twelve" and (peak or move):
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
                or (m == "twelve" and float(r["harm"]))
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
    for m in companion.RULES:
        if (
            quiet(index, m)
            and all(mean(m, k) < mean("twelve", k) for k in (*PRIMARY, "tail"))
            and mean(m, "harm") <= 0.72 * mean("repeat", "harm")
        ):
            scores[m] = sum(
                mean(m, k) * a
                for k, a in zip(KEYS[:-1], (0.65, 0.35, 0.20, 0.20, 0.12), strict=True)
            )
    if not scores:
        raise ValueError("Development rejected")
    return {"method": min(scores, key=scores.get), "scores": scores}


def validate(rows, method):
    if method not in companion.RULES:
        raise ValueError("Unknown rule")
    index = checked(rows, method)
    if not quiet(index, method):
        raise ValueError("Motion on a negative control")
    stats = {}
    for key in KEYS:
        start = "repeat" if key == "harm" else "twelve"
        stats[key] = summarize(matrix(index, start, key), matrix(index, method, key))
    test = simultaneous(
        *(
            np.column_stack([matrix(index, m, k).mean(1) for k in PRIMARY])
            for m in ("twelve", method)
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


def run(folder):
    folder.mkdir(mode=0o700)
    code = sources()
    sections = sha256_file(HERE.parent / "review/pack.py")
    method = None
    for name, seeds in (("development", DEV), ("validation", TEST)):
        with (
            (folder / (name + ".csv")).open("x") as stream,
            ProcessPoolExecutor(max_workers=4) as pool,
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
