"""Does the distance between two series' outlines say how wrong the chosen one is?

    python apart.py <folder of series.py> <out.jsonl> --cases 5 7 11

Labels are the pipeline's with the spine model (``<case>/<series>/spine``), the sagittal series is the
chosen one, and the truth is the thin mask. One row per bone or disc and other series: how far apart
the two outlines are (``fuse.companions``) and the error of the surface made from the sagittal slices.
"""

from __future__ import annotations

import argparse
import json
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from outlines import spine_labels, truth_of
from scipy.stats import spearmanr
from surfaces import MODEL_MM, compare_same_part, inside_box, table

from trasluz.core.volume import load_nifti
from trasluz.fuse.companions import Companion, side_views
from trasluz.mesh import DisplayParameters, build_meshes
from trasluz.prepare import interpolate_labels, refine_labels
from trasluz.verify.roundtrip import mask_surface


def rows_of(job: tuple[Path, str]) -> list[dict]:
    root, case = job

    def read(name):
        image = load_nifti(root / case / name / "image.nii.gz")
        labels, parts = spine_labels(root / case / name / "spine")
        return image.with_data(image.data.astype(np.float32)), labels, parts

    image, start, parts = read("sag")
    said = json.loads((root / case / "sag/spine/structures.json").read_text())
    names = {s["label"]: s["key"] for s in said["structures"]}
    done = refine_labels(image, start, MODEL_MM, keep={v for v, p in parts.items() if p != "bones"})
    others = []
    for name in ("ax", "cor"):
        seen, labels, kinds = read(name)
        others.append(Companion(name, seen, labels, {v for v, p in kinds.items() if p != "bones"}))
    _, record = side_views(image, done.labels, others, 1.0, MODEL_MM)
    full = interpolate_labels(done.labels, target_spacing_mm=1.0, outline=done.outline)
    show = table(v for v in np.unique(start.data) if v)
    meshes = build_meshes(done.labels, show, DisplayParameters(), filled=full.volume, outline=full.outline).meshes

    truth = inside_box(truth_of(root, case, "sag"), image)
    at = np.argwhere(truth.data > 0)
    q = np.rint(image.patient_to_index(truth.index_to_patient(at))).astype(int)
    ok = np.all((q >= 0) & (q < image.shape), axis=1)
    mine, theirs = start.data[tuple(q[ok].T)], truth.data[tuple(at[ok].T)]
    rows = []
    for v, part in parts.items():
        if part == "canal" or names[v] == "sacrum" or f"s{v}" not in meshes:
            continue
        kind = theirs < 100 if part == "bones" else theirs > 200  # how SPIDER numbers them
        count = np.bincount(theirs[(mine == v) & kind])
        if not len(count) or count.max() < 500:
            continue
        mesh = meshes[f"s{v}"].display
        goal = mask_surface(truth.with_data(truth.data == int(count.argmax())))
        error = compare_same_part(mesh, goal, mesh)
        rows += [
            {"case": case, "level": names[v], "part": part, "stack": s.stack_id, "apart": s.apart_mm,
             "limit": record.limit_mm, "error": error["mean"], "p95": error["p95"]}
            for s in record.structures
            if s.label == v and s.apart_mm is not None
        ]
    return rows


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--cases", nargs="+", required=True)
    a = p.parse_args()
    with Pool(3) as pool:
        rows = [r for part in pool.imap(rows_of, [(a.root, c) for c in a.cases]) for r in part]
    a.out.write_text("".join(json.dumps(r) + "\n" for r in rows))
    for part in ("bones", "discs"):
        for stack in ("ax", "cor"):
            q = [r for r in rows if (r["part"], r["stack"]) == (part, stack)]
            if len(q) < 4:
                continue
            apart, error = (np.array([r[k] for r in q]) for k in ("apart", "error"))
            rank = spearmanr(apart, error)
            print(f"{part} {stack}: {len(q)}, apart {apart.mean():.2f} mm (largest {apart.max():.2f}), "
                  f"over the limit {int((apart > q[0]['limit']).sum())}, "
                  f"rank correlation with the error {rank.statistic:.2f} (p {rank.pvalue:.3f})")


if __name__ == "__main__":
    main()
