"""Preserve both experimental passes and assemble the final limited changes on a copy."""

import os
import sys
from pathlib import Path
from statistics import fmean

import numpy as np
from interfaces import caps
from paired02 import select
from reference import BONES, DISCS, document, inventory, load_views, put, save, sealed, surfaces
from rescan import SERIES, TARGETS, previous

# isort: split
from contacts14 import seed

from trasluz.bench.judge import read_slices


def finish(pilot, out):
    pair = out / "paired"
    original = previous(out)
    choice = document(pair / "choice.json")
    if (
        choice["assembly"] != sealed(pair / "gold.npz")
        or choice["check"] != sealed(pair / "gold-audit.json")
        or not document(pair / "gold-audit.json")["passed"]
        or choice["pilot"] != sealed(pilot / "gold.npz")
    ):
        raise ValueError("Different input")
    final = surfaces(pair / "gold.npz")
    choice["paired"] = sealed(pair / "choice.json")
    amendments = {}
    for i, k in enumerate(DISCS):
        record = out / ("margin-" + k + ".json")
        r = document(record)
        proposal = record.with_suffix(".npz")
        if (
            r["a"] != sealed(pilot / (k + ".npz"))
            or r["b"] != sealed(out / (k + ".npz"))
            or r["selected"] != sealed(proposal)
            or select(r["first"], r["second"]) != r["selection"]
        ):
            raise ValueError("Different margin comparison")
        if choice["models"][k] == "prior" and r["selection"] != "prior":
            final[k] = surfaces(proposal)[k]
            choice["models"][k] = r["selection"]
            amendments[k] = sealed(record)
    for k, m in original.items():
        if not np.array_equal(final[k].triangles, m.triangles) or (
            np.array_equal(final[k].points, m.points)
            != (choice["models"].get(k, "prior") == "prior")
        ):
            raise ValueError("Topology or selection changed")
    seed(out / "prior-check.json")
    seed(pair / "gold-audit.json")
    report = inventory(out, final)
    print("Final audit", report["passed"], report["failures"], flush=True)
    if not report["passed"]:
        raise ValueError("Failed inventory")
    choice.update(
        amendments=amendments,
        assembly=save(out / "gold.npz", final),
        check=put(out / "gold-audit.json", report),
    )
    put(out / "choice.json", choice)
    changes = {}
    for i, k in enumerate(DISCS):
        changes[k] = caps(
            original[k],
            final[k],
            *[tuple(model[x] for x in BONES[i : i + 2]) for model in (original, final)],
        )
    put(out / "interfaces.json", {"parts": changes, "assembly": choice["assembly"]})


def aggregate(values):
    """Keep one common set per part, contrast and depth."""
    common = sorted(
        set.intersection(*(set(r) for entry in values.values() for r in entry.values()))
    )
    means = (
        {
            h: {k: fmean(row[i] for i in common) for k, row in methods.items()}
            for h, methods in values.items()
        }
        if common
        else {}
    )
    return {"common": common, "means": means, "scores": values}


def audit(out, volumes):
    choice = document(out / "choice.json")
    if choice["assembly"] != sealed(out / "gold.npz"):
        raise ValueError("Unbound assembly")
    prior = previous(out)
    final = surfaces(out / "gold.npz")
    views = load_views(out, volumes, SERIES)
    for key in TARGETS:
        series = {}
        stress = {}
        for name, (v, pose) in views.items():
            values = {}
            # Probe unoptimised section offsets without synthesising MRI between planes.
            for h in (0, -0.25, 0.25):
                values[str(h)] = {
                    k: {
                        i: 100 * r.net
                        for i, r in read_slices(
                            v, m, pose, height=h * v.thickness / v.interval_mm
                        ).items()
                    }
                    for k, m in [("prior", prior[key]), ("next", final[key])]
                }
            mid = aggregate({"0": values["0"]})
            if mid["common"]:
                series[name] = {
                    "means": mid["means"]["0"],
                    "common": mid["common"],
                    "scores": values["0"],
                }
            check = aggregate(values)
            if check["common"]:
                stress[name] = check
        mean = (
            {k: fmean(s["means"][k] for s in series.values()) for k in ("prior", "next")}
            if series
            else {}
        )
        result = {
            "assembly": choice["assembly"],
            "series": series,
            "mean": mean,
            "pairs": sum(len(s["common"]) for s in series.values()),
            "sensitivity": stress,
        }
        put(out / ("audit-" + key + ".json"), result)
        print(key, result["pairs"], mean, flush=True)


if __name__ == "__main__":
    os.umask(0o077)
    {"assemble": finish, "audit": audit}[sys.argv[1]](*map(Path, sys.argv[2:]))
