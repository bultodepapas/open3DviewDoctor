"""A second yardstick that no person drew: does a surface lie on an edge of the thin scan?

    python thin_edges.py <folder of starts.py> <folder of run_subjects.py> --cases 142 --starts spine ts

The masks do not lie on the steepest edge of their own image, so a judge that reads edges could be right about the
image and wrong about the masks. ``verify/image_edges.py`` is therefore also read on the thin scan, for every
candidate and for the mask's own surface (smoothed as the pipeline smooths). It is not a truth: the thick
sagittal and axial series were made from this scan, and it says that a surface follows an edge, not that the
edge is the right one. No judge sees it. Writes ``<case>-<start>.thin.json``.
"""

from __future__ import annotations

import argparse
import json
from multiprocessing import Pool
from pathlib import Path

import _paths  # noqa: F401
import numpy as np
from run_subjects import surfaces_of
from subject import read_image, read_labels, table
from truths import matched

from trasluz.mesh import DisplayParameters, build_meshes
from trasluz.verify.image_edges import blur, edge_agreement, surface_points


def one(job) -> str:
    root, runs, case, start = job
    picture = blur(read_image(root / case / "thin.nii.gz"))
    out: dict[str, dict] = {}

    def add(key, tag, mesh):
        got = edge_agreement(picture, *surface_points(mesh), blurred=True)
        if got is not None:
            out.setdefault(key, {})[tag] = [got.on_edge, got.displaced, got.offset_mm]

    for tag, model in surfaces_of(runs / f"{case}-{start}.npz").items():
        for key, mesh in model.items():
            add(key, tag, mesh)
    image = read_image(root / case / "sag/image.nii.gz")
    drawn, names = read_labels(root / case / "sag" / start)
    truth, label = matched(root, case, image, drawn, {k: v for v, k in names.items() if k in out})
    meshes = build_meshes(truth, table(int(v) for v in np.unique(truth.data) if v), DisplayParameters()).meshes
    for key, v in label.items():
        add(key, "mask", meshes[f"s{v}"].display)
    (runs / f"{case}-{start}.thin.json").write_text(json.dumps(out))
    return f"{case} {start} {len(out)}"


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("runs", type=Path)
    p.add_argument("--cases", nargs="+", required=True)
    p.add_argument("--starts", nargs="+", default=["spine", "ts"])
    p.add_argument("--workers", type=int, default=2)
    a = p.parse_args()
    jobs = [(a.root, a.runs, c, s) for s in a.starts for c in a.cases if (a.runs / f"{c}-{s}.npz").exists()]
    with Pool(a.workers) as pool:
        for said in pool.imap_unordered(one, jobs):
            print(said, flush=True)


if __name__ == "__main__":
    main()
