"""Generate guarded counterparts to the smoothing recipes. Freeze every alternative before scoring."""

import sys
from pathlib import Path

import numpy as np

LAB = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(LAB), str(LAB / "v4")]
from fairing import normal_roughness
from round3_fit import deform, geometry
from score import geometry as mask_check
from stage6 import verified, verify_sidecar, write, write_sidecar
from support_map import surface_data
from surface import group, read

from trasluz.core.hashing import sha256_file
from trasluz.core.volume import load_nifti

TAGS = ["v5", "v4", "fair_uniform", "fair_feature", "paired", "damped"]


def propose(model, evidence, limit, damped):
    rows = []
    for key, m in model.items():
        normals, areas = surface_data(m)
        codes = evidence[key]
        shifts = evidence[key + "__shift"]
        if (
            len(codes) != len(m.points)
            or not np.isfinite(shifts).all()
            or not np.isin(codes, [0, 1, 2, 3]).all()
        ):
            raise ValueError("Incorrect support map")
        if group(key) != "discs":
            continue
        keep = codes == 2
        weights = areas.copy()
        if damped:
            # Conflict sites act as stationary constraints. They cannot suggest a motion.
            keep = keep | (codes == 3)
            weights[codes == 3] *= 1.5
        target = np.where(codes == 2, np.clip(shifts, -0.6, 0.6), 0.0)
        rows.append(np.column_stack([m.points, normals, target, weights])[keep])
    rows = np.vstack(rows)
    settings = {"grid": 2.8, "spring": 0.25, "tether": 0.21, "limit": limit}
    new, _ = deform(model, rows, settings, mode="strict")
    info = geometry(model, new)
    if not info["passed"] or info["max_mm"] > limit + 0.0001:
        raise ValueError("Motion check failed")
    return new, {"settings": settings, "anchors": len(rows), "geometry": info}


def run(out):
    header = verified(out / "support.json")
    if header["model_sha256"] != verify_sidecar(out / "v5.npz") or header[
        "support_sha256"
    ] != verify_sidecar(out / "support.npz"):
        raise ValueError("Stale support field")
    model = read(out / "v5.npz")
    settings = {}
    with np.load(out / "support.npz", allow_pickle=False) as data:
        for tag, limit in [("paired", 0.18), ("damped", 0.09)]:
            meshes, settings[tag] = propose(model, data, limit, tag == "damped")
            path = out / (tag + ".npz")
            with path.open("xb") as stream:
                np.savez_compressed(
                    stream,
                    **{k + "__v": m.points for k, m in meshes.items()},
                    **{k + "__f": m.triangles for k, m in meshes.items()},
                )
            write_sidecar(path)
    write(
        out / "frozen.json",
        {"inputs": {t: verify_sidecar(out / (t + ".npz")) for t in TAGS}, "settings": settings},
    )
    print(settings)


def quality(base, out):
    import json

    frozen = verified(out / "frozen.json")["inputs"]
    if json.loads((base / "registration.json").read_text())["inputs"][
        "native.nii.gz"
    ] != sha256_file(base / "native.nii.gz"):
        raise ValueError("Unexpected masks")
    volume = load_nifti(base / "native.nii.gz")
    model = read(out / "v5.npz")
    results = {}
    for tag, digest in frozen.items():
        archive = out / (tag + ".npz")
        if verify_sidecar(archive) != digest:
            raise ValueError("Stale input")
        meshes = read(archive)
        if set(meshes) != set(model) or any(
            not np.array_equal(m.triangles, model[k].triangles) for k, m in meshes.items()
        ):
            raise ValueError("Connectivity has changed")
        stats, overlaps = mask_check(meshes, volume)
        discs = [k for k in meshes if group(k) == "discs"]
        result = {
            "dice": float(np.mean([stats[k]["dice"] for k in discs])),
            "roughness_mm": float(np.mean([normal_roughness(meshes[k]) for k in discs])),
            "topology_ok": all(
                s["closed"] and s["positive"] and s["components"] == 1 for s in stats.values()
            ),
            "shared_voxels": overlaps,
            "motion": geometry(model, meshes),
        }
        results[tag] = {**result, "parts": stats}
        print(tag, result, flush=True)
    write(out / "quality.json", results)


if __name__ == "__main__":
    if len(sys.argv) == 2:
        run(Path(sys.argv[1]))
    else:
        quality(*map(Path, sys.argv[1:]))
