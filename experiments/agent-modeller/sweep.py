"""Development patients only: which ways of filling the gaps come closer to the truth, and whether
the hold-out test, which needs no truth, would have said so.

python sweep.py <work folder> <out.jsonl>
"""

from __future__ import annotations

import json
import sys
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from studies import group
from truth import Truth

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "studio"))
from modeler import operations, workshop

from trasluz.core.structures import State, Tier
from trasluz.mesh import TriangleMesh
from trasluz.modeler import holdout, rules
from trasluz.modeler.measures import surface_numbers
from trasluz.modeler.rundir import RunFolder

VARIANTS = {
    "default": {},
    "reach 0.75": {"reach": 0.75},
    "reach 1": {"reach": 1.0},
    "reach 2": {"reach": 2.0},
    "reach 1 straight": {"reach": 1.0, "curve": 0.0},
    "reach 1 between 1": {"reach": 1.0, "between_smooth_px": 1.0},
    "reach 1 between 3": {"reach": 1.0, "between_smooth_px": 3.0},
    "reach 1 swell 0.05": {"reach": 1.0, "swell": 0.05},
    "follow 0.5": {"follow": 0.5},
    "follow 1": {"follow": 1.0},
    "reach 1 follow 1": {"reach": 1.0, "follow": 1.0},
    "reach 1 follow 1 swell 0.05": {"reach": 1.0, "follow": 1.0, "swell": 0.05},
    "reach 2 follow 2": {"reach": 2.0, "follow": 2.0},
}


def build(piece, chain) -> TriangleMesh | None:
    try:
        for name, given in chain:
            piece.points, piece.triangles = workshop.run(piece, name, **given)
    except (operations.Refused, ValueError):
        return None
    return TriangleMesh(piece.points, piece.triangles)


def piece_of(e, measured) -> operations.Piece:
    return operations.Piece(
        measured.points, measured.triangles, measured.points, measured.triangles,
        e.mask.data, e.outline.astype(float), e.mask.affine, e.pixel_mm, e.scan_ends,
    )  # fmt: skip


def job(task):
    work, study, run, key, chains = task
    run = RunFolder(work / "space/private/runs" / run / "out")
    truth = Truth(work, study)
    e, measured, label = run.evidence(key), run.measured(key), run.structure(key).label
    base = {"study": study, "key": key, "class": group(key)}
    own = run.numbers(key)
    score = holdout.compare(e, lambda p: holdout.pipeline_surface(e, p, None))
    rows = [base | {"way": "pipeline", **truth.error(measured, label), "decision": "measured",
                    "volume": own["volume_change_pct"], "holdout": score and score.error_mm}]  # fmt: skip
    for way, chain in chains.items():
        mesh = build(piece_of(e, measured), chain)
        if mesh is None:
            rows.append(base | {"way": way, "decision": "failed"})
            continue
        n = surface_numbers(mesh, e, measured)
        v = rules.judge(key, "main", "surface", n, tier=Tier.B, state=State.CARE, measured=own)
        score = holdout.compare(
            e, lambda p, chain=chain: build(workshop._held_out(piece_of(e, measured), p), chain)
        )
        rows.append(
            base | {"way": way, **truth.error(mesh, label), "decision": v.decision, "reasons": v.reasons,
                    "holdout": score and score.error_mm, "volume": n["volume_change_pct"],
                    "change_max": n.get("change_max_mm"), "added": n.get("added_max_px"),
                    "removed": n.get("removed_max_px"), "label_max": n.get("label_max_voxels")}
        )  # fmt: skip
    return rows


def table(rows, value="mean"):
    ways = list(dict.fromkeys(r["way"] for r in rows))
    classes = sorted({r["class"] for r in rows})
    print(f"{'':30s}" + "".join(f"{c[:10]:>11s}" for c in classes) + "   kept/modelled/rejected")
    for way in ways:
        mine = [r for r in rows if r["way"] == way]
        line = f"{way:30s}"
        for c in classes:
            x = [r[value] for r in mine if r["class"] == c and r.get(value) is not None]
            line += f"{np.mean(x):11.3f}" if x else f"{'-':>11s}"
        count = [sum(r["decision"] == d for r in mine) for d in ("measured", "modelled", "rejected")]
        print(line, "  ", "/".join(map(str, count)))


def main() -> None:
    work, out = Path(sys.argv[1]), Path(sys.argv[2])
    runs = json.loads((work / "runs.json").read_text())
    chains = {k: [("rebuild", v)] for k, v in VARIANTS.items()}
    tasks = [
        (work, study, run, key, chains)
        for study, run in runs.items()
        for key in RunFolder(work / "space/private/runs" / run / "out").shown()
    ]
    with Pool(9) as pool, out.open("w") as f:
        rows = []
        for part in pool.imap_unordered(job, tasks):
            rows += part
            f.writelines(json.dumps(r) + "\n" for r in part)
    for value in ("mean", "p95", "holdout", "volume"):
        print(value)
        table(rows, value)


if __name__ == "__main__":
    main()
