"""Retrospective reconciliation of two disjoint-slice proposals. Keep the first trial intact."""

import os
import sys
from pathlib import Path
from statistics import fmean

import numpy as np
from recheck import protect, split_score
from reference import DISCS, document, inventory, load_views, put, save, sealed, surfaces
from rescan import PARITY, SERIES, TARGETS, previous, versions

# isort: split
from contacts14 import seed

from trasluz.mesh import TriangleMesh


def select(a, b):
    """Veto a loss in either half. Resolve close calls in favour of an averaged displacement."""
    votes = {"prior": 0.0}
    if min(a["pairs"], b["pairs"]) < 5:
        return "prior"
    for k in a["mean"]:
        if k == "prior":
            continue
        gain = [s["mean"][k] - s["mean"]["prior"] for s in (a, b)]
        # Require support across contrasts and reject severe local losses.
        by_series = {}
        for r in (a, b):
            for name, row in r["series"].items():
                by_series.setdefault(name, []).append(row["means"][k] - row["means"]["prior"])
        delta = [fmean(x) for x in by_series.values()]
        if min(gain) < 0.03 or sum(d > 0 for d in delta) < 2 or min(delta) < -4:
            continue
        votes[k] = 0.65 * fmean(gain) + 0.35 * min(gain) - (0.12 if k == "blend" else 0.32)
    return max(votes, key=votes.get)


def reconcile(pilot, out, volumes):
    prior = previous(out)
    first = surfaces(pilot / "gold.npz")
    if (
        sealed(pilot / "prior.npz") != sealed(out / "prior.npz")
        or document(pilot / "choice.json")["assembly"] != sealed(pilot / "gold.npz")
        or not document(pilot / "gold-audit.json")["passed"]
    ):
        raise ValueError("Different pilot")
    views = load_views(out, volumes, SERIES)
    final = prior.copy()
    history = {}
    choices = {}
    inputs = {}
    for k in TARGETS:
        path = out / ("train-" + k + ".json")
        m = prior[k]
        right = versions(out, k, m)["local"]
        left = first[k]
        mix = TriangleMesh((left.points + right.points) / 2, m.triangles)
        options = {"prior": m, "first": left, "reverse": right, "blend": mix}
        records = []
        while True:
            a = split_score(options, views)
            b = split_score(options, views, True)
            key = select(a, b)
            records.append({"first": a, "second": b, "selected": key})
            if key in ("prior", "first"):
                break
            corrected, passes = protect(options[key], m)
            if not passes:
                break
            records[-1]["repair"] = passes
            options[key] = corrected
            if len(records) > 3:
                key = "prior"
                break
        if np.array_equal(options[key].points, m.points):
            key = "prior"
        print(k, key, [(r["selected"], len(r.get("repair", []))) for r in records], flush=True)
        final[k] = options[key]
        choices[k] = key
        history[k] = len(records)
        inputs[k] = put(
            path, {"trials": records, "choice": key, "proposal": sealed(out / (k + ".npz"))}
        )
    seed(out / "prior-check.json")
    seed(pilot / "gold-audit.json")
    report = inventory(out, final)
    print("Inventory", report["passed"], report["failures"], flush=True)
    if not report["passed"]:
        raise ValueError("Conflicts in reconciled version")
    pair = out / "paired"
    pair.mkdir(mode=0o700)
    put(pair / "gold-audit.json", report)
    put(out / "disc-keys.json", list(DISCS))
    put(
        pair / "choice.json",
        {
            "models": choices,
            "passes": history,
            "training": inputs,
            "assembly": save(pair / "gold.npz", final),
            "parity": PARITY,
            "prior": sealed(out / "prior.npz"),
            "check": sealed(pair / "gold-audit.json"),
            "pilot": sealed(pilot / "gold.npz"),
            "pilot_selection": sealed(pilot / "choice.json"),
            "retrospective": True,
        },
    )


if __name__ == "__main__":
    os.umask(0o077)
    reconcile(*map(Path, sys.argv[1:]))
