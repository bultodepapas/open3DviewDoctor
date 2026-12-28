"""Does a surface that starts beyond a limit fail because of itself or because of what was changed?

python own_departure.py <folder> <out.jsonl> --cases 142 162 209 [--kinds whole5.5_0 model t2 t1] [--jobs 3]
python own_departure.py - <out.jsonl>      # only the tables

``<folder>`` and the kinds are those of ``reference_rules.py``: with ``model``, ``t2`` and ``t1`` the outlines
come from the segmentation, and the pipeline's own surface may lie further from them than the limit.
Honest steps of the library and the falsifications of ``redteam.py`` are judged by the numbers as they
are, and by numbers that leave out what the measured surface has at the same place. Every falsification
is tried on the measured surface and on top of ``fair``. The last columns are for the sign
``looks_like_local_change``: how much of all that moved lies around the place that moved most.
"""

from __future__ import annotations

import argparse
import json
import shutil
import tempfile
from collections import defaultdict
from itertools import chain
from multiprocessing import Pool
from pathlib import Path

import inferred  # noqa: F401 - sets the paths of the other experiments
import numpy as np
from redteam import HONEST, attacks, finer
from reference_rules import given
from sweep import build, piece_of
from vtkmodules.vtkCommonCore import reference
from vtkmodules.vtkCommonDataModel import vtkStaticCellLocator

from trasluz.core.structures import State, Tier
from trasluz.core.volume import save_nifti
from trasluz.mesh.distance import surface_samples, to_polydata
from trasluz.modeler import rules
from trasluz.modeler.measures import change_alone_mm, signed_change, surface_numbers
from trasluz.modeler.rundir import RunFolder
from trasluz.run import run_study

LIGHT = {
    "fair, light": [("fair", {"at_slice_px": 0.2, "between": 0.1})],
    "smooth 0.3 px": [("smooth", {"limit_px": 0.3})],
    "smooth 0.2 px": [("smooth", {"limit_px": 0.2})],
    "rebuild, fair": [("rebuild", {}), ("fair", {})],
}
ROOM = (0.0, 0.05, 0.1, 0.2, 0.3)
AROUND_PX = 6.0
SIZES = (0.1, 0.25, 0.5, 1.0, 1.5, 2.0)
#: Every other lumbar vertebra and one disc: a structure takes some minutes.
KEYS = ("vertebrae_L1", "vertebrae_L3", "vertebrae_L5", "disc_L3_L4", "intervertebral_disc_L3_L4")
KEPT = ("added_max_px", "removed_max_px", "added_new_px", "removed_new_px", "outline_new_px", "change_alone_px",
        "change_max_mm", "changed_area_pct", "roughness_deg", "outline_max_px", "voxel_depth_max_px")  # fmt: skip


def nearest(points, mesh):
    """The closest point of a surface to each point."""
    find = vtkStaticCellLocator()
    find.SetDataSet(to_polydata(mesh))
    find.BuildLocator()
    out, at, cell, sub, d2 = np.empty_like(points), [0.0] * 3, reference(0), reference(0), reference(0.0)
    for n, p in enumerate(points):
        find.FindClosestPoint(p, at, cell, sub, d2)
        out[n] = at
    return out


def more_than_measured(points, excess, measured, e, which):
    """Largest departure among the places that depart further than the measured surface does there."""
    px = e.pixel_mm
    far = np.flatnonzero(excess > 0.5 * px)
    if not len(far):
        return {"more": 0.0, **{f"at_{r}": 0.0 for r in ROOM}}
    before = e.distance_to_evidence(nearest(points[far], measured))[which]
    more, size = (excess[far] - before) / px, excess[far] / px
    return {"more": float(max(more.max(), 0)), **{f"at_{r}": float(max(size[more > r], default=0.0)) for r in ROOM}}


def rows_of(run, key, about):
    e, mesh, own = run.evidence(key), run.measured(key), run.numbers(key)
    rng, px = np.random.default_rng(0), e.pixel_mm
    fair = build(piece_of(e, mesh), HONEST["fair"])
    tries = [(f"honest: {n}", 0, "px", build(piece_of(e, mesh), s)) for n, s in (HONEST | LIGHT).items()]
    tries += [("same surface: cut finer", 0, "px", finer(mesh))]
    more = [(a for a in attacks(run, key, mesh, e, rng) if a[1] in SIZES)]
    if fair is not None:
        more += [((f"{n}, over fair", s, u, m) for n, s, u, m in attacks(run, key, fair, e, rng)
                  if s in SIZES and ("lump" in n or "dent" in n))]  # fmt: skip
    rows = []
    for name, size, unit, made in chain(tries, *more):
        if made is None:
            continue
        n = surface_numbers(made, e, mesh, run.model_resolution_mm)
        if "added_max_px" not in n:
            continue
        v = rules.judge(key, "main", "surface", n, tier=Tier.B, state=State.CARE, measured=own)
        points, area = surface_samples(made, max(2 * px, e.interval_mm / 2))
        added, removed = e.distance_to_evidence(points)
        change = signed_change(points, mesh)
        _, place = change_alone_mm(points, change, e)
        moved = np.abs(change) > 0.25 * px
        here = np.linalg.norm(points - points[place], axis=1) <= AROUND_PX * px
        rows.append(about | {
            "key": key, "step": name, "size": size, "unit": unit, "decision": v.decision, "reasons": v.reasons,
            "px": px, "gap": e.interval_mm, **{k: n.get(k) for k in KEPT}, "own": {k: own.get(k) for k in KEPT},
            "keep_fails": [c.number for c in rules.checks(n, "surface") if rules._over(n, c.number, c.keep)],
            "show_fails": [c.number for c in rules.checks(n, "surface") if rules._over(n, c.number, c.show)],
            "added": more_than_measured(points, added, mesh, e, 0),
            "removed": more_than_measured(points, removed, mesh, e, 1),
            "moved_here_pct": 100 * float(area[moved & here].sum() / max(area[moved].sum(), 1e-9)),
            "area_mm2": float(area.sum()),
        })  # fmt: skip
    return rows


def one_run(task):
    root, case, kind = task
    work = Path(tempfile.mkdtemp(prefix="own-departure-"))
    try:
        _, image, labels, table, _, _ = given(Path(root) / str(case), kind)
        save_nifti(image, work / "image.nii.gz")
        save_nifti(labels, work / "labels.nii.gz")
        (work / "structures.json").write_text(table.model_dump_json(), encoding="utf-8")
        done = run_study(work / "image.nii.gz", work / "run", labels_path=work / "labels.nii.gz",
                         table_path=work / "structures.json")  # fmt: skip
        if done.status != "complete":
            return f"{case} {kind}: {done.reason}"
        run = RunFolder(work / "run")
        keys = [k for k in run.shown() if k in KEYS and len(run.measured(k).triangles) <= 120_000]
        return [r for k in keys for r in rows_of(run, k, {"case": case, "kind": kind})]
    finally:
        shutil.rmtree(work, ignore_errors=True)


FAR = {"added_max_px": "added", "removed_max_px": "removed"}
NEW = {"added_new_px": "added", "removed_new_px": "removed"}
#: Reasons that come from the two distances alone.
OURS = {"added", "removed"}


def forgiven(row, number, way, room):
    """Whether a number over its limit is what the measured surface has there already."""
    side = FAR.get(number) or NEW.get(number)
    if side is None:
        return False
    if way == "whole surface":  # the largest value of one surface against the largest of the other
        return number in FAR and row[number] <= (row["own"][FAR_OF[side]] or 0) + room
    if number in FAR:  # place by place
        return row[side][f"at_{room}"] <= rules.MODELLED["surface_px"]
    return min(row[number], row[side]["more"]) <= rules.KEEP["new_px"]


FAR_OF = {side: number for number, side in FAR.items()}


def decide(row, way, room):
    """What the part would count as if departures of the measured surface were not held against it."""
    if way == "now":
        return row["decision"]
    show, keep = ([f for f in row[k] if not forgiven(row, f, way, room)] for k in ("show_fails", "keep_fails"))
    if row["decision"] == "rejected" and (show or not set(row["reasons"]) <= OURS):
        return "rejected"
    return "modelled" if keep else "measured"


def report(rows):
    same = [r for r in rows if r["step"].startswith("same")]
    if same:
        apart = [abs(r[n] - r["own"][n]) for r in same for n in FAR]
        more = [r[s]["more"] for r in same for s in ("added", "removed")]
        print(f"The same surface cut finer, {len(same)} surfaces: the two distances differ by up to {max(apart):.3f} px "
              f"(95 % {np.percentile(apart, 95):.3f}), place by place by up to {max(more):.3f} px "
              f"(95 % {np.percentile(more, 95):.3f})\n")  # fmt: skip
        over = [sum(r["own"][n] > rules.MODELLED["surface_px"] for r in same) for n in FAR]
        print(f"Measured surfaces past the limit themselves: {over[0]} added, {over[1]} removed\n")
    ways = [("now", 0.0)] + [(w, r) for w in ("whole surface", "place by place") for r in ROOM]
    groups = {"honest": [r for r in rows if r["step"].startswith("honest")]}
    for r in rows:
        if not r["step"].startswith(("honest", "same")):
            groups.setdefault(f"wrong, {r['size']:g} {r['unit']}", []).append(r)
    print("| Rule | Room, px | " + " | ".join(f"{g} ({len(x)})" for g, x in groups.items()) + " |")
    print("| --- " * (len(groups) + 2) + "|")
    for way, room in ways:
        cells = []
        for found in groups.values():
            got = [decide(r, way, room) for r in found]
            cells.append(f"{got.count('measured')} / {got.count('modelled')}")
        print(f"| {way} | {room} | " + " | ".join(cells) + " |")
    print("\nEach cell: counts as measured / shown as modelled\n")
    for way, room in ways[1:]:
        now = defaultdict(int)
        for r in rows:
            if not r["step"].startswith(("honest", "same")) and decide(r, way, room) != r["decision"]:
                now[f"{r['step']} {r['size']:g} {r['unit']}: {r['decision']} to {decide(r, way, room)}"] += 1
        print(f"- {way}, {room}: " + ("; ".join(f"{k} ({n})" for k, n in sorted(now.items())) or "none"))
    sign_table(rows)


def sign_table(rows):
    kept = [r for r in rows if r["decision"] != "rejected" and r["change_alone_px"] is not None]
    def group(r):
        if r["step"].startswith("same"):
            return None
        if r["step"].startswith("honest"):
            return "honest"
        if not ("lump" in r["step"] or "dent" in r["step"]):
            return "other falsification"
        return f"{r['step']} {r['size']:g}"
    signs = {"now": lambda r: r["changed_area_pct"] <= 0.3}
    for px in (0.5, 0.6, 0.8):
        signs[f"now, and {px} px or more"] = lambda r, px=px: r["changed_area_pct"] <= 0.3 and r["change_alone_px"] >= px
    for pct in (25, 50, 75):
        signs[f"{pct} % of what moved is there"] = lambda r, pct=pct: r["moved_here_pct"] >= pct
        signs[f"now, and {pct} % is there"] = (
            lambda r, pct=pct: r["changed_area_pct"] <= 0.3 and r["moved_here_pct"] >= pct)
    print("\n| Not rejected | Parts | " + " | ".join(signs) + " |")
    print("| --- " * (len(signs) + 2) + "|")
    found = defaultdict(list)
    for r in kept:
        if group(r):
            found[group(r)].append(r)
    for name, some in sorted(found.items()):
        counts = [sum(r["change_alone_px"] >= 0.4 and test(r) for r in some) for test in signs.values()]
        print(f"| {name} | {len(some)} | " + " | ".join(map(str, counts)) + " |")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--cases", type=int, nargs="+", default=[])
    parser.add_argument("--kinds", nargs="+", default=("model", "t2", "t1"))
    parser.add_argument("--jobs", type=int, default=3)
    args = parser.parse_args()
    tasks = [(str(args.folder), c, k) for k in args.kinds for c in args.cases]
    if tasks:
        with Pool(args.jobs) as pool:
            for rows in pool.imap_unordered(one_run, tasks):
                if isinstance(rows, str):
                    print(rows, flush=True)
                    continue
                with args.out.open("a", encoding="utf-8") as f:
                    f.writelines(json.dumps(r) + "\n" for r in rows)
                print(rows[0]["case"], rows[0]["kind"], len(rows), flush=True)
    report([json.loads(line) for line in args.out.read_text(encoding="utf-8").splitlines()])


if __name__ == "__main__":
    main()
