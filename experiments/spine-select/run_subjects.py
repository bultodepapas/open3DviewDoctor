"""Every candidate, every judge's raw numbers and the distance to the truth, for each person and start.

    python run_subjects.py <folder of starts.py> <out> --cases 142 162 --starts spine ts --shape <lumbar.npz>

Writes ``<out>/<case>-<start>.json`` and the surfaces beside it. rules.py and report.py read the JSON.
"""

from __future__ import annotations

import argparse
import json
import os
import time
import traceback
from multiprocessing import Pool
from pathlib import Path

import _paths  # noqa: F401
import numpy as np
from makers import CORONAL, NOT_HIDDEN, closed, makers, roughness_pct
from measures import REFERENCE, edge_shares, signed, v10
from subject import group, open_subject
from truths import Against, goals, overlaps

from trasluz.mesh import TriangleMesh
from trasluz.mesh.distance import distance_to_surface
from trasluz.modeler import holdout
from trasluz.modeler.evidence import Evidence

LOUD = bool(os.environ.get("LOUD"))


def hidden(e: Evidence, halves: dict, origin: int) -> list | None:
    """Mean distance (mm) and slices at the hidden slices. ``halves``: {phase of the scan: mesh}."""
    if len(e.slices) < holdout.MIN_SLICES or len(halves) < 2:
        return None
    scores = [holdout.score(m, e, (phase - origin) % 2) for phase, m in halves.items()]
    found = holdout.total(scores)
    return None if found is None else [found.error_mm, found.slices]


def one(job) -> str:
    root, out, case, start, shape_file, wanted = job
    clock = time.perf_counter()
    seconds = {}

    def lap(name):
        nonlocal clock
        now = time.perf_counter()
        seconds[name] = round(seconds.get(name, 0) + now - clock, 2)
        clock = now
        if LOUD:
            print(case, start, name, seconds[name], flush=True)

    subject, series = open_subject(root, case, start)
    lap("open")
    views = {REFERENCE: subject.reference}
    lap("make ref")
    halves = {p: subject.half(p) for p in holdout.PHASES}
    half_views = {REFERENCE: {p: h.reference for p, h in halves.items()}}
    lap("halves ref")
    failed = {}
    for tag, make in makers(shape_file).items():
        if wanted and tag not in wanted:
            continue
        if start == "ts" and tag in ("map", "v5"):
            continue  # that model has no 1 mm map of these parts and no single discs
        try:
            made = make(subject)
            bad = [k for k, m in made.items() if not closed(m)]
            for k in bad:
                failed.setdefault(tag, {})[k] = "not closed"
            views[tag] = {k: m for k, m in made.items() if k not in bad and k in subject.reference}
        except Exception as error:  # noqa: BLE001 - a maker that fails is a result
            failed[tag] = {"all": f"{type(error).__name__}: {error}", "trace": traceback.format_exc()[-600:]}
            lap("make " + tag)
            continue
        lap("make " + tag)
        if tag in NOT_HIDDEN:
            continue
        try:
            half_views[tag] = {p: make(h) for p, h in halves.items()}
        except Exception as error:  # noqa: BLE001
            failed[tag + " halves"] = {"all": f"{type(error).__name__}: {error}"}
        lap("halves " + tag)

    raw = {"v10": {}, "signed": {}, "edges": {}}
    for slot, (image, matrix, thickness) in series.items():
        if slot != "home":  # made with this series, so only J3 reads it
            raw["v10"][slot] = v10(views, image, matrix, thickness)
            lap("judge v10")
            raw["signed"][slot] = signed(views, image, matrix, thickness)
            lap("judge owned and regions")
        raw["edges"][slot] = edge_shares(views, image, matrix)
        lap("judge edges")

    truth = goals(root, case, subject.image, subject.drawn, subject.wanted)
    lap("truth")
    rows = {}
    for key, reference in subject.reference.items():
        against = Against(truth[key], reference) if key in truth else None
        e = Evidence.of(subject.labels, subject.wanted[key], 2)
        origin = int(np.rint(subject.labels.patient_to_index(e.mask.affine[:3, 3])[2]))
        row = {"group": group(key), "slices": len(e.slices), "same_part": against and against.share, "tags": {}}
        for tag, model in views.items():
            if key not in model:
                continue
            mesh = model[key]
            same = mesh.points.shape == reference.points.shape and np.array_equal(mesh.triangles, reference.triangles)
            if same:
                far = np.linalg.norm(mesh.points - reference.points, axis=1)
            else:
                far = distance_to_surface(mesh.points, reference)
            row["tags"][tag] = {
                "moved_mean": float(far.mean()), "moved_max": float(far.max()),
                "roughness_pct": roughness_pct(mesh, reference), "coronal": tag in CORONAL,
                "overlap": overlaps(key, mesh, subject.reference),
            }  # fmt: skip
            lap("facts")
            if tag in half_views:
                pair = {p: m[key] for p, m in half_views[tag].items() if key in m}
                row["tags"][tag]["hidden"] = hidden(e, pair, origin)
                lap("judge hidden")
            if against:
                row["tags"][tag]["truth"] = against.of(mesh)
                lap("truth")
        rows[key] = row
    out.mkdir(parents=True, exist_ok=True)
    said = {"case": case, "start": start, "series": subject.log["series"], "v7": subject.log.get("v7"), "helped": subject.log.get("helped"),
           
            "shape_refused": subject.log.get("shape refused"), "failed": failed, "seconds": seconds,
            "structures": rows, "raw": raw}  # fmt: skip
    np.savez_compressed(
        out / f"{case}-{start}.npz",
        **{f"{tag}|{k}|p": m.points.astype("f4") for tag, v in views.items() for k, m in v.items()},
        **{f"{tag}|{k}|t": m.triangles.astype("i4") for tag, v in views.items() for k, m in v.items()},
    )
    (out / f"{case}-{start}.json").write_text(json.dumps(said, default=float))
    return f"{case} {start} {sum(seconds.values()):.0f} s failed {({k: v.get('all', len(v)) for k, v in failed.items()})}"


def surfaces_of(path: Path) -> dict[str, dict[str, TriangleMesh]]:
    out = {}
    with np.load(path) as d:
        for name in d.files:
            tag, key, what = name.split("|")
            if what == "p":
                out.setdefault(tag, {})[key] = TriangleMesh(d[name].astype(float), d[f"{tag}|{key}|t"].astype(np.int64))
    return out


def guarded(job) -> str:
    try:
        return one(job)
    except Exception:  # noqa: BLE001
        return f"{job[2]} {job[3]} FAILED\n{traceback.format_exc()}"


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--cases", nargs="+", required=True)
    p.add_argument("--starts", nargs="+", default=["spine", "ts"])
    p.add_argument("--shape", type=Path, required=True)
    p.add_argument("--makers", nargs="*", default=[])
    p.add_argument("--workers", type=int, default=2)
    a = p.parse_args()
    jobs = [(a.root, a.out, c, s, a.shape, a.makers) for s in a.starts for c in a.cases
            if not (a.out / f"{c}-{s}.json").exists()]  # fmt: skip
    with Pool(a.workers, maxtasksperchild=1) as pool:
        for said in pool.imap_unordered(guarded, jobs):
            print(said, flush=True)
    print("finished", flush=True)


if __name__ == "__main__":
    main()
