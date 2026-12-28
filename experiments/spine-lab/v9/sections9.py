"""Bind 3D endpoints to independent central sections in native registered coordinates."""

import json
import sys
from pathlib import Path

import numpy as np
from compare9 import frozen
from cuts import intersect
from distances import compare
from fit9 import TARGETS, group, parent, read, verified, verify_sidecar, write, write_sidecar
from native8 import save_pack
from planes7 import compare_paths, encode
from score import geometry

from trasluz.core.hashing import sha256_file
from trasluz.core.volume import load_nifti
from trasluz.mesh import to_polydata
from trasluz.simulate.section import Plane, contours


def project(data, out):
    old = parent(data)
    study = verified(data / "round8/signal.json")
    original = verified(old / "planes.json")
    if study["parent"] != verify_sidecar(old / "manifest.json") or study["prior"] != len(original):
        raise ValueError("Grid mismatch")
    core = frozen(out)
    combined = read(out / "combined.npz")
    for k, m in read(old / "combined.npz").items():
        want = core.get(k, m)
        if not np.array_equal(combined[k].points, want.points) or not np.array_equal(
            combined[k].triangles, want.triangles
        ):
            raise ValueError("Incorrect assembly")
    curves = {}
    packed = []
    polys = {k: to_polydata(m) for k, m in core.items()}
    errors = []
    for i, row in enumerate(study["frames"], 1):
        a = np.array(row["matrix"])
        if i <= len(original) and not np.allclose(a, original[i - 1]["matrix"], atol=1e-6, rtol=0):
            raise ValueError("Plane mismatch")
        plane = Plane(np.empty(row["size"], "u1"), a, row["thickness"])
        cut_matrix = a.copy()
        cut_matrix[:3, 3] -= 1.7e-7 * a[:3, 2]
        paths = {}
        for k, m in core.items():
            other = list(intersect(polys[k], cut_matrix))
            paths[k] = contours(m, plane)
            lines = [plane.place(z) for z in paths[k]]
            if lines or other:
                errors.append(compare_paths(lines, other))
            if i <= len(original):
                for j, line in enumerate(lines):
                    curves[f"{i}__{k}__{j}"] = line.astype("<f4")
        packed.append(encode(paths))
    if not errors or not np.isfinite(errors).all() or np.max(errors) > 0.005:
        raise ValueError("Section engines disagree")
    digest = save_pack(out / "v9.pack", packed)
    path = out / "v9_cuts.npz"
    with path.open("xb") as f:
        np.savez_compressed(f, **curves)
    write(
        out / "sections.json",
        {
            "combined": verify_sidecar(out / "combined.npz"),
            "selection": verify_sidecar(out / "selection.json"),
            "pack": digest,
            "cuts": write_sidecar(path),
            "frames": len(packed),
            "checks": len(errors),
            "max_length_error_mm": float(np.max(errors, axis=0)[0]),
            "max_vertex_gap_mm": float(np.max(errors, axis=0)[1]),
        },
    )
    print(len(packed), len(curves), len(errors), np.max(errors, axis=0))


def audit(data, out):
    old = parent(data)
    parts = frozen(out)
    before = read(old / "v7.npz")
    mask = data / "base/native.nii.gz"
    if (
        sha256_file(mask)
        != json.loads((data / "base/registration.json").read_text())["inputs"][mask.name]
    ):
        raise ValueError("Changed native grid")
    grid = load_nifti(mask)
    checks = {}
    for name, items in [("v8", before), ("v9", parts)]:
        metrics, count = geometry(items, grid)
        if count or not all(
            z["closed"] and z["components"] == 1 and z["positive"] for z in metrics.values()
        ):
            raise ValueError("Failed geometric consistency")
        checks[name] = metrics
    gaps = {}
    for key, mesh in parts.items():
        if group(key) in TARGETS:
            gaps[key] = compare(before[key], mesh, step=1.0)[0]
    write(
        out / "audit.json",
        {
            "selection": verify_sidecar(out / "selection.json"),
            "surface": gaps,
            "grid": checks,
            "shared_voxels": 0,
        },
    )
    print("Audited", len(gaps), "parts")


if __name__ == "__main__":
    {"project": project, "audit": audit}[sys.argv[1]](Path(sys.argv[2]), Path(sys.argv[3]))
