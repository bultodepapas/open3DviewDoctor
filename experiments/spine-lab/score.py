"""Mask consistency and held-out image contrast are different tests."""

import json
import sys
from pathlib import Path

import numpy as np
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree
from surface import adjacency, dice, group, read
from witness import _sample, evaluate, summarize

from trasluz.core.hashing import sha256_file
from trasluz.core.volume import load_nifti
from trasluz.mesh.surface import mesh_stats
from trasluz.mesh.voxelise import revoxelise
from trasluz.segment.spine import names_of


def roughness(m):
    # Area-stratified normals within a fixed physical radius, not one graph edge.
    p, n = _sample(m, 17)
    pairs = cKDTree(p).query_pairs(1.5, output_type="ndarray")
    dist = np.linalg.norm(p[pairs[:, 0]] - p[pairs[:, 1]], axis=1)
    a, b = pairs[dist >= 0.9].T
    dot = (n[a] * n[b]).sum(1)
    return float(np.mean(np.degrees(np.arccos(np.clip(dot, -1, 1))))) if len(dot) else None


def geometry(meshes, fine):
    ids = {v: k for k, v in names_of(set(np.unique(fine.data))).items()}
    stats = {}
    occupied = np.zeros(fine.shape, "?")
    conflicts = 0
    for name, m in meshes.items():
        info = mesh_stats(m)
        target = fine.data == ids[name]
        mask = revoxelise(m, fine)
        conflicts += int(np.count_nonzero(occupied & mask))
        occupied |= mask
        stats[name] = {
            "dice": dice(mask, target),
            "roughness": roughness(m),
            "components": int(
                connected_components(adjacency(m), directed=False, return_labels=False)
            ),
            "closed": info.watertight,
            "triangles": info.n_triangles,
            "positive": info.signed_volume_mm3 > 0,
            "mm3": info.signed_volume_mm3,
        }
    return stats, conflicts


def run_eval(base, out, method, names):
    reg = json.loads((base / "registration.json").read_text())
    path = out / (method + ".npz")
    meshes = read(path)
    geo, conflicts = geometry(meshes, load_nifti(base / "native.nii.gz"))
    summary, rows = {}, {}
    for name in names:
        step = reg["series"][name]
        if not step["accepted"]:
            continue
        image = base / f"{name}.nii.gz"
        if sha256_file(image) != reg["inputs"][image.name]:
            raise ValueError("Image changed since registration")
        scores = evaluate(meshes, load_nifti(image), np.array(step["matrix"]))
        rows[name] = scores
        summary[name] = summarize(scores)
    result = {
        "geometry": geo,
        "conflict_voxels": conflicts,
        "edges": rows,
        "summary": summary,
        "digest": sha256_file(path),
    }
    (out / (method + ".metrics.json")).write_text(json.dumps(result, indent=2, allow_nan=False))
    return result


def brief(result):
    s = {}
    for g, row in result["summary"]["t1"].items():
        parts = [v for name, v in result["geometry"].items() if g == "all" or group(name) == g]
        if not parts:
            continue
        s[g] = {k: round(row[k], 4) if row[k] != None else None for k in ("on_edge", "displaced")}
        s[g].update(
            {
                k: round(float(np.mean([p[k] for p in parts])), 4)
                for k in ("dice", "roughness", "components")
            }
        )
    return s


if __name__ == "__main__":
    base, out = map(Path, sys.argv[1:3])
    if len(sys.argv) == 3:
        table = {}
        for method in ["reference", "native", "fusion", "anchored"]:
            if not (out / (method + ".npz")).exists():
                continue
            result = run_eval(base, out, method, ["t1"])
            table[method] = brief(result)
            print(method, result["conflict_voxels"], table[method], flush=True)
        (out / "development.json").write_text(json.dumps(table, indent=2))
    else:
        for method in sys.argv[3:]:
            result = run_eval(
                base,
                out,
                method,
                list(json.loads((base / "registration.json").read_text())["series"]),
            )
            print(method, result["conflict_voxels"], brief(result), flush=True)
