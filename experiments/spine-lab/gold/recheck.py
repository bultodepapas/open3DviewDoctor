"""Freeze by development slices. Compare the same assembled surfaces on complementary slices."""

import os
import sys
from pathlib import Path
from statistics import fmean

import numpy as np
from reference import (
    CORE,
    DISCS,
    check,
    document,
    inventory,
    load_views,
    put,
    save,
    sealed,
    surfaces,
)
from rescan import PARITY, SERIES, TARGETS, previous, versions

# isort: split
from contacts14 import seed
from disc13 import ramp
from scipy.spatial import cKDTree

from trasluz.bench.judge import read_slices
from trasluz.mesh import TriangleMesh
from trasluz.mesh.contact import self_crossings


def split_score(models, views, audit=False):
    """Use common evaluable paired slices, same weight per series within a part."""
    rows = {}
    for name, (view, pose) in views.items():
        half = PARITY[name] ^ int(audit)
        samples = {}
        for k, m in models.items():
            readings = read_slices(view, m, pose, half=half)
            samples[k] = {s: 100 * r.net for s, r in readings.items()}
        common = sorted(set.intersection(*(set(x) for x in samples.values())))
        if not common:
            continue
        if any((n - 1) % 2 != half or n < 1 for n in common):
            raise ValueError("Unexpected slice numbering")
        rows[name] = {
            "common": common,
            "scores": samples,
            "means": {k: fmean(v[s] for s in common) for k, v in samples.items()},
        }
    return {
        "series": rows,
        "pairs": sum(len(x["common"]) for x in rows.values()),
        "mean": {k: fmean(x["means"][k] for x in rows.values()) for k in models} if rows else {},
    }


def choose(result):
    """Require repeatable local improvement over the baseline in at least two series."""
    choices = {"prior": 0.0}
    scores = result["mean"]
    if len(result["series"]) >= 2 and result["pairs"] >= 5:
        for k in ("gentle", "local"):
            deltas = [s["means"][k] - s["means"]["prior"] for s in result["series"].values()]
            if sum(x > 0 for x in deltas) >= 2 and min(deltas) > -3.0:
                choices[k] = scores[k] - scores["prior"] - (0.12 if k == "gentle" else 0.28)
    return max(choices, key=choices.get)


def assess(out, volumes, keys, audit=False):
    prior = previous(out)
    if audit:
        rec = document(out / "choice.json")
        if rec["assembly"] != sealed(out / "gold.npz"):
            raise ValueError("Freeze decisions before audit")
        final = surfaces(out / "gold.npz")
    views = load_views(out, volumes, SERIES)
    for key in keys:
        if key not in TARGETS:
            raise ValueError("Invalid target")
        if audit:
            models = {"prior": prior[key], "next": final[key]}
        else:
            models = versions(out, key, prior[key])
        result = split_score(models, views, audit)
        if not audit:
            result["selection"] = choose(result)
            result["proposal"] = sealed(out / (key + ".npz"))
        result["prior"] = sealed(out / "prior.npz")
        print(
            key,
            result["pairs"],
            {k: round(v, 2) for k, v in result["mean"].items()},
            result.get("selection", ""),
            flush=True,
        )
        put(out / (("audit-" if audit else "train-") + key + ".json"), result)


def protect(m, before):
    """Roll back questionable faces locally. Both tests must be clean, including adjacent folds."""
    history = []
    for radius in (2.7, 4.0, 7.5, 11.0):
        ids = self_crossings(m)
        if not len(ids):
            ids = self_crossings(m, tolerance_mm=1e-6)
        bad = np.flatnonzero((m.area_vectors() * before.area_vectors()).sum(1) <= 0)
        if not len(ids) and not len(bad):
            return m, history
        faces = np.unique(np.r_[ids.ravel(), bad])
        fixed = np.unique(m.triangles[faces].ravel())
        d = cKDTree(before.points[fixed]).query(before.points)[0]
        w = ramp(d, 0.45, radius)
        m = TriangleMesh(before.points + w[:, None] * (m.points - before.points), before.triangles)
        history.append({"fixed_faces": faces.tolist(), "taper_mm": radius})
    return before, history + [{"retained_prior": True}]


def freeze(out, volumes):
    prior = previous(out)
    final = prior.copy()
    choices = {}
    inputs = {}
    repairs = {}
    views = load_views(out, volumes, SERIES)
    for key in TARGETS:
        path = out / ("train-" + key + ".json")
        rec = document(path)
        selected = choose(rec)
        if (
            rec["proposal"] != sealed(out / (key + ".npz"))
            or rec["prior"] != sealed(out / "prior.npz")
            or rec["selection"] != selected
        ):
            raise ValueError("Stale choice")
        inputs[key] = sealed(path)
        options = versions(out, key, prior[key])
        refined, history = (
            protect(options[selected], prior[key]) if selected != "prior" else (prior[key], [])
        )
        if history:
            # Re-evaluate the actual repaired option. A different preference reverts the edit.
            options[selected] = refined
            repeat = split_score(options, views)
            repairs[key] = {"passes": history, "trial": selected, "evaluation": repeat}
            if choose(repeat) != selected or np.array_equal(refined.points, prior[key].points):
                refined = prior[key]
                selected = "prior"
        choices[key] = selected
        final[key] = refined
        print(key, selected, len(history), flush=True)
    seed(out / "prior-check.json")
    report = inventory(out, final)
    print("Inventory", report["passed"], report["failures"], flush=True)
    if not report["passed"]:
        raise ValueError("Conflicts")
    put(out / "gold-audit.json", report)
    put(out / "disc-keys.json", list(DISCS))
    put(
        out / "choice.json",
        {
            "models": choices,
            "repairs": repairs,
            "training": inputs,
            "assembly": save(out / "gold.npz", final),
            "parity": PARITY,
            "prior": sealed(out / "prior.npz"),
            "check": sealed(out / "gold-audit.json"),
        },
    )


def manifest(out):
    g = check(out)
    base = document(out / "prior.json")
    choice = document(out / "choice.json")
    if choice["assembly"] != sealed(out / "gold.npz") or choice["check"] != sealed(
        out / "gold-audit.json"
    ):
        raise ValueError("Changed geometry")
    for key in TARGETS:
        if choice["training"][key] != sealed(out / ("train-" + key + ".json")):
            raise ValueError("Changed training")
    notes = {
        "gentle": "Half of the bounded displacement",
        "local": "Bounded local displacement",
        "prior": "Retained from GOLD 01",
        "rim": "Only the peripheral profile was adjusted",
        "caps": "Only the cap profiles were adjusted",
        "agree": "Only the portion shared by both displacements",
        "blend": "Average of complementary native-plane corrections",
        "first": "First pass retained by paired image review",
        "reverse": "Complementary pass retained by paired image review",
    }
    info = {
        "edition": "GOLD 02",
        "source": base["source"],
        "volume": base["volume"],
        "assembly": choice["assembly"],
        "prior": choice["prior"],
        "marks": sealed(out / "marks.json"),
        "changed": [k for k, v in choice["models"].items() if v != "prior"],
        "core": list(CORE),
        "context": [k for k in g["parts"] if k not in CORE],
        "review": {k: notes[v] + ". Provisional." for k, v in choice["models"].items()},
        "basis": {
            n: sealed(out / n)
            for n in (
                "choice.json",
                "prior.json",
                "previous-release.json",
                "gold-audit.json",
                "marks.json",
                "disc-keys.json",
            )
        },
    }
    put(out / "gold.json", info)


if __name__ == "__main__":
    os.umask(0o077)
    mode = sys.argv[1]
    out = Path(sys.argv[2])
    if mode in ("train", "audit"):
        assess(out, Path(sys.argv[3]), sys.argv[4:] or TARGETS, mode == "audit")
    elif mode == "freeze":
        freeze(out, Path(sys.argv[3]))
    elif mode == "manifest":
        manifest(out)
    else:
        raise ValueError("Unexpected mode")
