"""Contrast a sealed virtual follow-up with its parent at fixed signal and common support."""

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mrscan"))
from scanner import LEVELS, NAMES, document, fractions, inputs, load_nifti, put, sealed


def samples(folder, source, key, row, weights, control):
    plan, guide, geom = source
    idx, x, valid, owner, disc = fractions(folder, guide, geom, key, plan["stacks"][key]["shape"])
    take = valid & (idx[2] % 2 == 1)
    pos = np.ravel_multi_index(tuple(axis[take] for axis in idx), plan["stacks"][key]["shape"])
    result = (
        pos,
        np.abs(x[take] @ np.array([weights, row["weights"][2]]).T),
        np.where(disc[take] >= 0.65, owner[take], 0),
    )
    return (*result, x[take], np.array(weights)) if control else result


def held_core(parent, candidate):
    """Keep the parent central fractions where they fit. Transfer the remainder to the rim."""
    result = candidate.copy()
    start = NAMES.index("rim")
    if NAMES[start + 1 :] != tuple(LEVELS):
        raise ValueError("Unexpected material order")
    total = candidate[:, start:].sum(1)
    core = parent[:, start + 1 :]
    central = core.sum(1)
    result[:, start + 1 :] = core * np.minimum(1, total / np.maximum(central, 1e-9))[:, None]
    result[:, start] = np.maximum(0, total - central)
    return result


def common(a, b, signal):
    ids, left, right = np.intersect1d(a[0], b[0], return_indices=True)
    y = signal.ravel()[ids]
    pred = np.column_stack([a[1][left, 0], b[1][right]])
    if len(a) > 3:
        control = held_core(a[3][left], b[3][right])
        pred = np.column_stack([pred, np.abs(control @ a[4])])
    errors = abs(pred - y[:, None])
    regions = {"all": np.ones(len(ids), bool)}
    for i, k in enumerate(LEVELS, 1):
        regions[k] = (a[2][left] == i) & (b[2][right] == i)
    return {
        "lost": len(a[0]) - len(ids),
        "added": len(b[0]) - len(ids),
        "regions": {
            k: {"n": int(m.sum()), "mae": errors[m].mean(0).tolist()}
            for k, m in regions.items()
            if m.any()
        },
    }


def compare(old, new, volumes, gold, control=False):
    paths = (old, new)
    src = [inputs(p) for p in paths]
    runs = [document(p / "results.json") for p in paths]
    if (
        src[0][0]["stacks"] != src[1][0]["stacks"]
        or src[0][1] != src[1][1]
        or src[0][0]["release"] != sealed(gold / "previous-release.json")
        or src[1][0]["release"] != sealed(gold / "release.json")
    ):
        raise ValueError("Unpaired sources")
    for p, r in zip(paths, runs, strict=True):
        if r["geometry"] != sealed(p / "geometry.json") or tuple(r["columns"]) != NAMES:
            raise ValueError("Unbound signal")
    out = {
        "inputs": [sealed(p / "results.json") for p in paths],
        "columns": ["parent", "same_weights", "refit"],
        "series": {},
    }
    if control:
        out["columns"].append("parent_core")
    for k, row in src[0][0]["stacks"].items():
        f = volumes / (k + ".nii.gz")
        rec = [r["series"][k] for r in runs]
        if rec[0]["window"] != rec[1]["window"] or sealed(f) != row["hash"]:
            raise ValueError("Unpaired signal")
        arr = [
            samples(p, s, k, r, rec[0]["weights"][2], control)
            for p, s, r in zip(paths, src, rec, strict=True)
        ]
        result = common(*arr, load_nifti(f).data / rec[0]["window"])
        out["series"][k] = result
        print(k, result["regions"]["all"], flush=True)
    put(new / ("control.json" if control else "paired.json"), out)


if __name__ == "__main__":
    compare(*map(Path, sys.argv[1:5]), control=sys.argv[5:] == ["--fixed-core"])
