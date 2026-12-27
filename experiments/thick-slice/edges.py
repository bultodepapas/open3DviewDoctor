"""Do the outlines lie on edges of the image, and does a series that had no part in them agree?

    python edges.py <out folder of series.py or fine_truth.py> --cases 142 --pairs t2:t1 [--degraded 0.5]

Outlines are refined on the first series of a pair and judged on the second, after registration.
``model``: as given, without its steps; ``refined``: moved to the image's edges; ``noise``: refined
on the same image with its slices shuffled, so that its edges have nothing to do with the patient.

``--spine``: start from the pipeline's own labels, ``<case>/<series>/spine/labels.nii.gz``, where the
spine model with its 1 mm grid drew the vertebrae and discs. ``refined`` is then what the pipeline
does, ``refined-all`` moves every outline, ``refined-1mm`` does so as for a model of 1 mm.
"""

from __future__ import annotations

import argparse
import json
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from outlines import degraded, spine_labels, truth_of
from surfaces import MODEL_MM, inside_box, model_labels

from trasluz.core.volume import Volume, load_nifti
from trasluz.fuse.register import register
from trasluz.prepare.refine import refine_labels
from trasluz.verify.image_edges import blur, edge_agreement, outline_points

SPINE_MM = 1.0


def job(task):
    root, case, pair, wobble, spine = task
    own, _, judge = pair.partition(":")
    if not all((root / str(case) / n / "image.nii.gz").exists() for n in (own, judge)):
        return []

    def read(name) -> Volume:
        image = load_nifti(root / str(case) / name / "image.nii.gz")
        return image.with_data(image.data.astype(np.float32))

    image, second = read(own), read(judge)
    if wobble:
        truth = inside_box(truth_of(root, case, own), image)
        start = degraded(image, truth, MODEL_MM, wobble, sum(map(ord, str(case))))
    elif spine:
        start, names = spine_labels(root / str(case) / own / "spine")
    else:
        start = model_labels(root / str(case) / own, image)
    found = register(image, second, start.data > 0)
    keep = {v for v, part in names.items() if part != "bones"} if spine else ()
    done = refine_labels(image, start, MODEL_MM, keep=keep)
    axis = int(np.argmax(image.spacing))
    order = np.random.default_rng(0).permutation(image.shape[axis])
    wrong = refine_labels(image.with_data(np.take(image.data, order, axis)), start, MODEL_MM)
    images = {"own": (blur(image), np.eye(4))}
    if found.accepted:  # a refused series judges nothing
        images["second"] = (blur(second), found.matrix)
    fine = refine_labels(image, start, SPINE_MM) if spine else None
    every = refine_labels(image, start, MODEL_MM) if spine else None
    rows = []
    for v in (int(v) for v in np.unique(start.data) if v):
        ways = {
            "model": outline_points(start, v, step_mm=MODEL_MM),
            "refined": outline_points(done.labels, v, done.outline),
            "noise": outline_points(wrong.labels, v, wrong.outline),
        }
        if fine:
            ways["model"] = outline_points(start, v, step_mm=SPINE_MM)
            ways["refined-all"] = outline_points(every.labels, v, every.outline)
            ways["refined-1mm"] = outline_points(fine.labels, v, fine.outline)
        if wobble:
            ways["truth"] = outline_points(on_grid(truth, image), v)
        for way, (points, normals) in ways.items():
            for name, (picture, matrix) in images.items():
                p = points @ matrix[:3, :3].T + matrix[:3, 3]
                got = edge_agreement(picture, p, normals @ matrix[:3, :3].T, blurred=True)
                if got:
                    row = {"case": str(case), "pair": pair, "label": v, "way": way, "on": name}
                    rows.append(row | vars(got) | {"part": names[v] if spine else part_of(v)})
    print(case, pair, found.reason, round(found.disagreement_mm, 3), round(found.shift_mm, 2), flush=True)
    return rows


def part_of(label: int) -> str:
    return "discs" if label == 100 else "bones"


def on_grid(truth: Volume, image: Volume) -> Volume:
    ijk = np.stack(np.meshgrid(*map(np.arange, image.shape), indexing="ij"), -1).reshape(-1, 3)
    q = np.rint(truth.patient_to_index(image.index_to_patient(ijk))).astype(int)
    ok = np.all((q >= 0) & (q < truth.shape), axis=1)
    out = np.zeros(len(q), np.uint8)
    out[ok] = truth.data[tuple(q[ok].T)]
    return image.with_data(out.reshape(image.shape))


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("--cases", nargs="+", required=True)
    p.add_argument("--pairs", nargs="+", default=["t2:t1", "t1:t2"])
    p.add_argument("--degraded", type=float, default=0.0)
    p.add_argument("--spine", action="store_true")
    p.add_argument("--workers", type=int, default=3)
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    with Pool(a.workers) as pool:
        tasks = [(a.root, c, q, a.degraded, a.spine) for c in a.cases for q in a.pairs]
        rows = [r for part in pool.imap(job, tasks) for r in part]
    if a.out:
        a.out.write_text("".join(json.dumps(r) + "\n" for r in rows))
    print(f"{'pair':10s} {'part':6s} {'judged on':9s} {'way':11s} parts on_edge displaced offset")
    for pair in a.pairs:
        for part in ("bones", "discs", "canal"):
            for on in ("own", "second"):
                for way in ("model", "refined", "refined-all", "refined-1mm", "noise", "truth"):
                    q = [r for r in rows if (r["pair"], r["on"], r["way"], r["part"]) == (pair, on, way, part)]
                    if q:
                        w = [r["points"] for r in q]
                        v = [np.average([r[k] for r in q], weights=w) for k in ("on_edge", "displaced")]
                        print(f"{pair:10s} {part:6s} {on:9s} {way:11s} {len(q):5d} {v[0]:7.3f} {v[1]:9.3f} {np.nanmean([r['offset_mm'] for r in q]):6.3f}")


if __name__ == "__main__":
    main()
