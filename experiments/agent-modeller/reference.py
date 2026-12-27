"""A fitted reference shape against the pipeline, on thick stacks cut from thin labels.

python reference.py <spider folder> <reference.npz> <out.jsonl> [--set dev|held] [--step 5]

Every ``step``-th thin slice is kept. The pipeline fills the gaps as it does by default (reach
chosen by hold-out). The reference is fitted to the same slices. Both are compared with the thin
labels, and each is also asked to predict every second of the kept slices from the others.

``mean``, ``p95`` and ``max`` are distances to the smoothed surface of the thin labels. That favours a
smooth answer, so ``wrong`` stands beside them: the volume of the thin voxels that a surface puts on the
wrong side, over the area of the true surface, in mm. No smoothing enters it.

``--step 0`` takes the outlines that the dataset gives for the patient's own T2 slices instead.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from multiprocessing import Pool
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "studio"), str(ROOT / "experiments" / "thick-slice")]
from common import DEV, HELD_OUT, covered, crop, load_mask, slice_normal, surface_error, thicken
from compare import displayed, table
from modeler import operations, workshop
from modeler.reference import read

from trasluz.mesh import DisplayParameters, TriangleMesh, build_meshes
from trasluz.mesh.voxelise import revoxelise
from trasluz.modeler import holdout
from trasluz.modeler.evidence import Evidence
from trasluz.prepare import interpolate_labels

LEVELS = (1, 2, 3, 4, 5, 6, 7)


def piece_of(e, mesh=None, shape=None, edge_shift=None):
    none = np.zeros((0, 3))
    p, t = (none, none.astype(int)) if mesh is None else (mesh.points, mesh.triangles)
    return operations.Piece(
        p, t, p, t, e.mask.data, e.outline.astype(float), e.mask.affine, e.pixel_mm, e.scan_ends,
        edge_shift, shape,
    )  # fmt: skip


def made(piece, name, **given):
    try:
        points, triangles = workshop.run(piece, name, **given)
    except (operations.Refused, ValueError) as error:
        return None, str(error)
    return TriangleMesh(points, triangles), None


def pipeline(thick):
    """The pipeline's surfaces and the reach it chose for each label."""
    filled = interpolate_labels(thick, target_spacing_mm=1.0)
    labels = [int(v) for v in np.unique(thick.data) if v]
    built = build_meshes(thick, table(labels), DisplayParameters(), filled=filled.volume)
    reach = {s.label: s.reach_intervals for s in filled.record.structures}
    return {v: built.meshes[f"s{v}"].display for v in labels if f"s{v}" in built.meshes}, reach


WAYS = {
    "rebuild": ("rebuild", {"outline_smooth_px": 0.5}),
    "reference": ("fit_reference", {}),
}


def job(task):
    root, shape_file, case, step, phase, ways = task
    shape = read(shape_file)
    thin = crop(load_mask(root, case, "t2_SPACE"))
    thick = thicken(thin, step, phase) if step else crop(load_mask(root, case, "t2"))
    if not step:
        thin = covered(thin, thick)
    labels = [v for v in LEVELS if (thick.data == v).any() and (thin.data == v).any()]
    truth = displayed(thin, [int(v) for v in np.unique(thin.data) if v])
    ours, reach = pipeline(thick)
    normal, rows = slice_normal(thin), []

    def errors(mesh, v):
        wrong = (revoxelise(mesh, thin) != (thin.data == v)).sum() * np.prod(thin.spacing)
        area = np.linalg.norm(truth[v].area_vectors(), axis=1).sum()
        return surface_error(mesh, truth[v], normal, side) | {"wrong": float(wrong / area)}

    side = 1.5 * max(thin.spacing)
    for v in labels:
        e = Evidence.of(thick, v, 2)
        cut = bool(set(e.slices.tolist()) & set(e.scan_ends))
        base = {"case": case, "label": v, "step": step, "phase": phase, "cut": cut}
        base["slices"] = len(e.slices)
        held = holdout.compare(e, lambda p: holdout.pipeline_surface(e, p, None, reach=reach.get(v)))
        rows.append({**base, "way": "pipeline", **errors(ours[v], v),
                     "held": held and held.error_mm})  # fmt: skip
        piece = piece_of(e, shape=shape)
        for name in ways:
            op, given = WAYS[name]
            start = time.monotonic()
            mesh, why = made(piece, op, **given)
            took = time.monotonic() - start
            if mesh is None:
                rows.append({**base, "way": name, "refused": why})
                continue

            def build(p, op=op, given=given):
                return made(workshop._held_out(piece, p), op, **given)[0]

            held = holdout.compare(e, build)
            rows.append({**base, "way": name, **errors(mesh, v),
                         "held": held and held.error_mm, "seconds": round(took, 1)})  # fmt: skip
    return rows


def report(rows) -> None:
    ways = list(dict.fromkeys(r["way"] for r in rows))
    for title, some in (("whole", lambda r: not r["cut"]), ("cut by the scan", lambda r: r["cut"])):
        part = [r for r in rows if some(r)]
        keys = {(r["case"], r["label"], r["phase"]) for r in part}
        for w in ways:
            keys &= {(r["case"], r["label"], r["phase"]) for r in part if r["way"] == w and "mean" in r}
        if not keys:
            continue
        print(f"\n{title}: {len(keys)} vertebrae that every way made")
        base = {(r["case"], r["label"], r["phase"]): r for r in part if r["way"] == "pipeline"}
        for w in ways:
            mine = {(r["case"], r["label"], r["phase"]): r for r in part if r["way"] == w}
            line = f"{w:14s}"
            for value in ("mean", "p95", "max", "wrong", "held"):
                x = [mine[k][value] for k in keys if mine[k].get(value) and base[k].get(value)]
                line += f" {value} {np.mean(x):.3f}" if x else ""
            better = sum(mine[k]["mean"] < base[k]["mean"] for k in keys)
            fewer = sum(mine[k]["wrong"] < base[k]["wrong"] for k in keys)
            predicts = [mine[k]["held"] < base[k]["held"] for k in keys if mine[k]["held"] and base[k]["held"]]
            print(line, f"| closer in {better}, less wrong in {fewer}, predicts better in {sum(predicts)} of {len(predicts)}")
    refused = [r for r in rows if "refused" in r]
    print("refused:", len(refused), sorted({r["refused"][:60] for r in refused}))


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("spider", type=Path)
    p.add_argument("shape", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--set", choices=("dev", "held"), default="dev")
    p.add_argument("--step", type=int, default=5)
    p.add_argument("--phases", default="2")
    p.add_argument("--ways", default=",".join(WAYS))
    p.add_argument("--workers", type=int, default=4)
    a = p.parse_args()
    cases = DEV if a.set == "dev" else HELD_OUT
    tasks = [
        (a.spider, a.shape, c, a.step, int(ph), a.ways.split(",")) for c in cases for ph in a.phases.split(",")
    ]
    with Pool(a.workers) as pool:
        rows = [r for part in pool.imap(job, tasks) for r in part]
    a.out.write_text("".join(json.dumps(r) + "\n" for r in rows))
    report(rows)


if __name__ == "__main__":
    main()
