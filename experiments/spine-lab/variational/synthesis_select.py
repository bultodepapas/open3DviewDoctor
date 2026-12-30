"""Choose one recipe on development seeds. A test set cannot select a recipe."""

import json
import sys
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from pathlib import Path

import numpy as np
import synthesis
import synthesis_fit as fit
import synthesis_variant
import ten_blend
import ten_trial

from trasluz.core.hashing import sha256_file

HERE = Path(__file__).resolve().parent
GRID = list(product(range(3), (0.8, 1.05, 1.3), (0.0, 0.8, 1.0)))
KEYS = ("adaptive", "tensor", "cubic", *(f"trial-{i}" for i in range(len(GRID))))


def signatures():
    return {
        **ten_blend.sources(),
        **{
            k: sha256_file(HERE / k)
            for k in (
                "synthesis.py",
                "synthesis_fit.py",
                "synthesis_variant.py",
                "synthesis_select.py",
            )
        },
    }


def propose(p, weights):
    c = ten_blend.candidates(p)
    x = c["adaptive"]
    yield x
    yield c["tensor"]
    yield synthesis_variant.solve(p, c)
    cap = synthesis.limit(p, x)
    delta = [np.zeros_like(x) for w in weights]
    for j, term in enumerate(synthesis.basis(p, c)):
        for i, w in enumerate(weights):
            delta[i] += float(w[j]) * term
    for k, strength, step in GRID:
        yield synthesis.refine(p, x, delta[k], cap, strength, step)


def metrics(p, actual, target, pairs):
    inserted = np.broadcast_to((np.arange(len(actual)) % 3 != 0)[:, None, None], actual.shape)
    edges = inserted & (np.linalg.norm(np.gradient(actual), axis=0) >= 0.12)
    shape = ten_trial.surface(actual, p.spacing)
    diagonal = np.linalg.norm(p.spacing * np.array(actual.shape))
    if not len(shape) or not edges.any():
        raise ValueError("Empty test object")
    for x, slab in pairs:
        diff = abs(x - actual)
        yield [
            float(diff[inserted].mean()),
            float(diff[edges].mean()),
            float(abs(slab - target).mean()),
            *ten_trial.shape_errors(shape, ten_trial.surface(x, p.spacing), diagonal),
        ]


def measure(args):
    seed, case, weights = args
    p, masked, actual, target = fit.problems(seed, case)
    pairs = zip(
        propose(p, weights), (masked.project(z)[4] for z in propose(masked, weights)), strict=True
    )
    return list(metrics(p, actual, target, pairs))


def select(errors):
    table = np.asarray(errors)
    if table.shape != (len(fit.DEV), len(ten_blend.CASES), len(KEYS), 5) or not np.all(
        np.isfinite(table) & (table > 0)
    ):
        raise ValueError("Bad development matrix")
    means = table.mean((0, 1))
    relative = means / means[0]
    # Equal weight to five log ratios. Also penalize the largest average
    # ratio and degradation on the least favorable individual stress.
    grouped = table.mean(0)
    worst = (grouped / grouped[:, 0:1]).max((0, 2))
    score = (
        np.mean(np.log(relative), axis=1)
        + 0.5 * np.max(np.log(relative), axis=1)
        + 0.10 * np.log(worst)
    )
    i = int(np.argmin(score))
    if i < 3 or np.any(relative[i] >= 1):
        raise ValueError("No combined recipe cleared the reference")
    return {
        "chosen": KEYS[i],
        "parameters": list(GRID[i - 3]),
        "score": dict(zip(KEYS, score.tolist(), strict=True)),
        "means": dict(zip(KEYS, means.tolist(), strict=True)),
        "worst_ratio": dict(zip(KEYS, worst.tolist(), strict=True)),
    }


def run(folder):
    folder.mkdir(mode=0o700)
    stamp = signatures()
    weights = fit.fit()
    with ProcessPoolExecutor(max_workers=3) as pool:
        rows = list(pool.map(measure, [(s, c, weights) for s in fit.DEV for c in ten_blend.CASES]))
    table = np.asarray(rows).reshape(len(fit.DEV), len(ten_blend.CASES), len(KEYS), 5)
    selected = select(table)
    if stamp != signatures():
        raise ValueError("Changed code")
    with (folder / "development.json").open("x") as f:
        json.dump(
            {
                "weights": weights,
                "code": stamp,
                "selection": selected,
                "errors": table.tolist(),
                "fit": list(fit.FIT),
                "development": list(fit.DEV),
                "cases": list(ten_blend.CASES),
                "metrics": list(ten_trial.METRICS),
            },
            f,
            allow_nan=False,
        )
    print(selected["chosen"], selected["parameters"])
    for k in ("adaptive", "cubic", "tensor", selected["chosen"]):
        print(k, selected["means"][k], selected["worst_ratio"][k])


if __name__ == "__main__":
    run(Path(sys.argv[1]))
