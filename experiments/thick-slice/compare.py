"""Compare every candidate with the thin-scan masks. Writes one JSON row per structure and method.

python compare.py <spider folder> <out.jsonl> --cases dev --methods all --workers 6
"""

from __future__ import annotations

import argparse
import json
import time
from multiprocessing import Pool
from pathlib import Path

import candidates
import numpy as np
from common import (
    DEV,
    HELD_OUT,
    boundary,
    covered,
    crop,
    dice,
    extent,
    load_mask,
    on_grid,
    refined,
    slab,
    slice_normal,
    structure_class,
    surface_error,
    thicken,
)

from trasluz.core.structures import Structure, StructureTable
from trasluz.mesh import TriangleMesh, build_meshes
from trasluz.mesh.net import extract_net

N = 5  # output slices per measured slice: 0.66 mm at 3.3 mm, 0.9 mm at 4.5 mm
EXACT_T2 = (7, 18, 22, 162)  # published thick T2 mask equals the resampled thin one (Dice >= 0.997)
MAIN = ((5, 0), (5, 2), (5, 4), (4, 0), (4, 2))  # every n-th thin slice, first slice
PLANS = {"main": MAIN, "slab": ((-5, 0), (-5, 2)), "published": ((0, 0),)}


def table(labels) -> StructureTable:
    def row(v):
        name = f"s{v}"
        return Structure(
            label=v, key=name, clinical_name=name, name_en=name, name_es=name, model="SPIDER"
        )

    return StructureTable(structures=[row(int(v)) for v in labels])


def along_slices(volume, labels) -> dict[int, TriangleMesh]:
    """Surface-level candidate: points move along the slice normal only, at most half an interval."""
    net = extract_net(np.searchsorted([0, *labels], volume.data))
    normal = slice_normal(volume)
    half = abs(volume.affine[:3, 2] @ normal) / 2
    start = volume.index_to_patient(net.corners)
    a, b = net.quads.ravel(), np.roll(net.quads, -1, axis=1).ravel()
    pairs = np.unique(np.concatenate([np.stack([a, b], 1), np.stack([b, a], 1)]), axis=0)
    count = np.bincount(pairs[:, 0], minlength=len(start))
    height, up = start @ normal, np.zeros(len(start))
    for _ in range(60):
        for step in (0.5, -0.53):
            now = height + up
            mean = np.bincount(pairs[:, 0], now[pairs[:, 1]], len(start)) / count
            up = np.clip(up + step * (mean - now), -half, half)
    points = start + up[:, None] * normal
    out = {}
    for n, v in enumerate(labels, start=1):
        quads = net.quads[(net.labels == n).any(axis=1)]
        used, quads = np.unique(quads, return_inverse=True)
        quads = quads.reshape(-1, 4)
        out[v] = TriangleMesh(points[used], np.concatenate([quads[:, :3], quads[:, [0, 2, 3]]]))
    return out


def displayed(volume, labels) -> dict[int, TriangleMesh]:
    built = build_meshes(volume, table(labels)).meshes
    return {v: built[f"s{v}"].display for v in labels if f"s{v}" in built}


def outputs(thick, thin, methods):
    """Label map per method, then the meshes to measure for it."""
    pitch, gap = thick.spacing[:2], thick.spacing[2]
    labels = [int(v) for v in np.unique(thick.data) if v]
    for name in methods:
        base, _, suffix = name.partition("+")
        start = time.perf_counter()
        if base in ("nearest", "surface-z"):
            volume = thick
        elif base == "truth":  # what smoothing alone does to a perfect result
            volume = thin
        elif base == "linear":
            volume = refined(thick, candidates.linear(thick.data, N), N)
        elif base == "prepare":
            from trasluz.prepare import interpolate_labels

            # As it was when this was measured, before the reach was chosen per structure.
            volume = interpolate_labels(thick, target_spacing_mm=gap / N, choose_reach=False).volume
        else:
            data = candidates.shape_based(thick.data, N, pitch, gap, candidates.RULES[base])
            volume = refined(thick, data, N)
        seconds = time.perf_counter() - start
        meshes = None
        if base == "surface-z":
            meshes = along_slices(volume, labels)
        elif suffix in ("display", "smooth"):
            meshes = displayed(volume, labels)
        yield name, volume, meshes, seconds


def job(task):
    root, case, step, phase, methods = task
    thin = crop(load_mask(root, case, "t2_SPACE"))
    if step == 0:
        thick = crop(load_mask(root, case, "t2"))
        thin = covered(thin, thick)
    elif step < 0:  # slices with thickness: the majority label across it
        thick = slab(thin, -step, phase)
    else:
        thick = thicken(thin, step, phase)
    normal, rows = slice_normal(thin), []
    labels = [int(v) for v in np.unique(thin.data) if v]
    truth = {v: boundary(thin, v) for v in labels}
    smooth = {}
    if any(m.endswith("+smooth") for m in methods):
        smooth = displayed(thin, labels)
    for name, volume, meshes, seconds in outputs(thick, thin, methods):
        back = on_grid(volume, thin)
        target = smooth if name.endswith("+smooth") else truth  # like with like
        for v in labels:
            a, b = back == v, thin.data == v
            row = {
                "case": case, "step": step, "phase": phase, "slice_mm": thick.spacing[2],
                "method": name, "label": v, "class": structure_class(v), "seconds": seconds,
                "dice": dice(a, b), "missing": not (volume.data == v).any(),
            }  # fmt: skip
            if not row["missing"]:
                mesh = boundary(volume, v) if meshes is None else meshes[v]
                row |= surface_error(mesh, target[v], normal, 1.5 * thin.spacing[2])
                size = (volume.data == v).sum() * volume.voxel_volume_mm3
                true = b.sum() * thin.voxel_volume_mm3
                row["volume_pct"] = float(100 * (size - true) / true)
                got, real = extent(volume, v, normal), extent(thin, v, normal)
                row["end_errors"] = [real[0] - got[0], got[1] - real[1]]  # > 0: reaches too far
            rows.append(row)
    return rows


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--cases", choices=("dev", "held", "all"), default="dev")
    p.add_argument("--methods", nargs="+", default=["all"])
    p.add_argument("--plan", choices=PLANS, default="main")
    p.add_argument("--workers", type=int, default=6)
    a = p.parse_args()
    cases = {"dev": DEV, "held": HELD_OUT, "all": DEV + HELD_OUT}[a.cases]
    methods = a.methods
    if methods == ["all"]:
        methods = ["nearest", "nearest+display", "linear", "surface-z", *candidates.RULES]
    if a.plan == "published":
        cases = [c for c in cases if c in EXACT_T2]
    tasks = [(a.root, c, step, phase, methods) for c in cases for step, phase in PLANS[a.plan]]
    with Pool(a.workers) as pool, a.out.open("w") as f:
        for rows in pool.imap_unordered(job, tasks):
            f.writelines(json.dumps(r) + "\n" for r in rows)
            f.flush()


if __name__ == "__main__":
    main()
