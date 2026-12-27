"""Does choosing the reach per structure by hold-out test bring the surface closer to the truth?

python reach.py <spider> <pancreas-ct> <out.jsonl> --set dev|held|fresh [--plan main|report10]
python reach.py - - <out.jsonl> --set torso --torso <folder from torso.py> --plan torso

Pipeline as on main ("fixed 0.5"), the other reaches for every structure alike, and the choice.
Label maps go through the pipeline's own mesh stage, with its fallback to repeated slices. One row
per structure, position and method.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from multiprocessing import Pool
from pathlib import Path
from unittest.mock import patch

import numpy as np
from common import boundary, slice_normal, slices_last, surface_error, thicken
from compare import displayed, table
from torso import torso_class

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent-modeller"))
from studies import SETS, group, structure, thin_labels

from trasluz.core.volume import Volume, load_nifti
from trasluz.mesh import build_meshes, signed_volume_mm3
from trasluz.prepare import check_measured_slices, interpolate, interpolate_labels

CASES = SETS | {"fresh": {"abdomen": (10, 11, 12, 13, 14, 16, 17, 18, 19, 20)}}
PLANS = {
    "report10": ((5, 2),),
    "three": ((5, 0), (5, 2), (5, 4)),
    "torso": ((3, 0), (3, 1), (3, 2)),
    "main": ((5, 0), (5, 2), (5, 4), (4, 0), (4, 2)),
}
FIXED = (0.5, 0.75, 1.0)


def torso(folder: Path, name: str) -> Volume:
    """Slices along the body, cropped to the labels."""
    labels = load_nifti(folder / f"{name}.nii.gz")
    along = int(np.abs(labels.direction[2]).argmax())
    where = np.argwhere(labels.data)
    lo, hi = np.maximum(where.min(axis=0) - 14, 0), where.max(axis=0) + 15
    affine = labels.affine.copy()
    affine[:3, 3] = labels.index_to_patient(lo)
    part = labels.data[tuple(slice(a, b) for a, b in zip(lo, hi, strict=True))]
    return slices_last(Volume(part.astype(np.uint8), affine), along)


def filled_maps(thick):
    for reach in FIXED:
        with patch.object(interpolate, "USUAL_REACH", reach):
            start = time.perf_counter()
            done = interpolate_labels(thick, target_spacing_mm=1.0, choose_reach=False)
        yield f"fixed {reach:g}", done, time.perf_counter() - start
    start = time.perf_counter()
    done = interpolate_labels(thick, target_spacing_mm=1.0, choose_reach=True)
    yield "chosen", done, time.perf_counter() - start


def job(task):
    roots, region, case, step, phase = task
    thin = torso(roots[region], case) if region == "torso" else thin_labels(roots, region, case)
    thick, normal = thicken(thin, step, phase), slice_normal(thin)
    labels = [int(v) for v in np.unique(thick.data) if v]
    thin = thin.with_data(np.where(np.isin(thin.data, labels), thin.data, 0))  # some fall between
    target, side = displayed(thin, labels), 1.5 * max(thin.spacing)
    exact = {v: boundary(thin, v) for v in labels}
    true = {v: (thin.data == v).sum() * thin.voxel_volume_mm3 for v in labels}
    rows = []
    for method, done, seconds in filled_maps(thick):
        assert check_measured_slices(thick, done).outcome == "pass"
        built = build_meshes(thick, table(labels), filled=done.volume).meshes
        for f in done.record.structures:
            v, mesh = f.label, built[f"s{f.label}"]
            a = surface_error(mesh.display, target[v], normal, side)
            b = surface_error(mesh.display, exact[v], normal, side)
            rows.append({
                "study": f"{region}-{case}", "step": step, "phase": phase, "method": method,
                "gap_mm": thick.spacing[2], "label": v,
                "class": torso_class(v) if region == "torso" else group(structure(v, region).key),
                "slices": f.measured_slices, "reach": f.reach_intervals, "filled": mesh.filled,
                "hold_out": f.hold_out and f.hold_out.model_dump(), "seconds": seconds,
                "mean": a["mean"], "p95": a["p95"], "max": a["max"],
                "mean_voxels": b["mean"], "p95_voxels": b["p95"], "max_voxels": b["max"],
                "map_volume_pct": 100 * (f.volume_mm3 / true[v] - 1),
                "map_change_pct": f.volume_change_pct,
                "mesh_volume_pct": 100 * (signed_volume_mm3(mesh.display) / true[v] - 1),
            })  # fmt: skip
    return rows


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("spider", type=Path)
    p.add_argument("abdomen", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--set", choices=[*CASES, "torso"], default="dev")
    p.add_argument("--plan", choices=PLANS, default="main")
    p.add_argument("--torso", type=Path)
    p.add_argument("--workers", type=int, default=8)
    a = p.parse_args()
    roots = {"spine": a.spider, "abdomen": a.abdomen, "torso": a.torso}
    if a.set == "torso":
        names = (f.name.removesuffix(".nii.gz") for f in sorted(a.torso.glob("*.nii.gz")))
        CASES["torso"] = {"torso": [n for n in names if not n.endswith("-all")]}
    tasks = [
        (roots, region, case, step, phase)
        for step, phase in PLANS[a.plan]
        for region, cases in CASES[a.set].items()
        for case in cases
    ]
    with Pool(a.workers) as pool, a.out.open("w") as f:
        for rows in pool.imap_unordered(job, tasks):
            f.writelines(json.dumps(r) + "\n" for r in rows)
            f.flush()


if __name__ == "__main__":
    main()
