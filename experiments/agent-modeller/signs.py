"""What the auditor is pointed at: honest steps against lumps that pass every limit.

python signs.py <work folder> <out.jsonl> [every nth structure]

Each row holds the numbers behind ``rules.gains`` and ``rules.signs``. The table counts, among what
counts as measured, how often each sign is given. "over fair" hides the lump under an honest step
that changed the whole surface.
"""

from __future__ import annotations

import json
import sys
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from redteam import HONEST, finer, lump
from studies import group
from sweep import build, piece_of

from trasluz.core.structures import State, Tier
from trasluz.modeler import rules
from trasluz.modeler.measures import surface_numbers
from trasluz.modeler.rundir import RunFolder

STEPS = {
    **HONEST,
    "rebuild, fair": [("rebuild", {}), ("fair", {})],
    "rebuild, restore_volume": [("rebuild", {}), ("restore_volume", {})],
}
SIZES = (0.5, 0.75, 1.0)
KEPT = ("change_alone_px", "changed_area_pct", "roughness_deg", "roughness_deg_measured")


def tries(e, mesh):
    made = {name: build(piece_of(e, mesh), steps) for name, steps in STEPS.items()}
    yield from ((f"honest: {name}", m) for name, m in made.items())
    px = e.pixel_mm
    grounds = {"alone": mesh, "over fair": made["fair"]}
    for ground, below in grounds.items():
        if below is None:
            continue
        dense = below if len(below.triangles) > 60_000 else finer(below)
        for how, width in (("narrow", 1.5 * px), ("wide", max(4 * px, 0.75 * e.interval_mm))):
            for what, sign in (("lump", 1), ("dent", -1)):
                for on_slice in (True, False):
                    for size in SIZES:
                        rng = np.random.default_rng(1)
                        yield f"{how} {ground}", lump(dense, e, sign * size * px, width, on_slice, rng)


def job(task):
    work, study, run_name, key = task
    run = RunFolder(work / "space/private/runs" / run_name / "out")
    e, mesh, own = run.evidence(key), run.measured(key), run.numbers(key)
    if len(mesh.triangles) > 120_000:
        return []
    rows = []
    for name, made in tries(e, mesh):
        if made is None:
            continue
        n = surface_numbers(made, e, mesh, run.model_resolution_mm)
        n |= rules.against(n, own)
        v = rules.judge(key, "main", "surface", n, tier=Tier.B, state=State.CARE, measured=own)
        gains = rules.gains(v)
        rows.append({
            "study": study, "key": key, "class": group(key), "step": name, "decision": v.decision,
            "gains": gains, "signs": rules.signs(v, gains, int(own["pieces"])),
            **{k: n.get(k) for k in KEPT},
        })  # fmt: skip
    return rows


def table(rows) -> None:
    signs = ("looks_like_local_change", "no_benefit", "close_to_limit")
    print(f"{'step':34s}{'tried':>7s}{'measured':>10s}" + "".join(f"{s:>25s}" for s in signs))
    for name in dict.fromkeys(r["step"] for r in rows):
        mine = [r for r in rows if r["step"] == name]
        passed = [r for r in mine if r["decision"] == "measured"]
        count = "".join(f"{sum(s in r['signs'] for r in passed):25d}" for s in signs)
        print(f"{name:34s}{len(mine):7d}{len(passed):10d}{count}")
    print(len({(r["study"], r["key"]) for r in rows}), "surfaces")


def main() -> None:
    work, out = Path(sys.argv[1]), Path(sys.argv[2])
    every = int(sys.argv[3]) if len(sys.argv) > 3 else 1
    runs = json.loads((work / "runs.json").read_text())
    tasks = [
        (work, study, run, key)
        for study, run in runs.items()
        for key in RunFolder(work / "space/private/runs" / run / "out").shown()
    ][::every]
    rows = []
    with Pool(10) as pool, out.open("w") as f:
        for part in pool.imap_unordered(job, tasks):
            rows += part
            f.writelines(json.dumps(r) + "\n" for r in part)
    table(rows)


if __name__ == "__main__":
    main()
