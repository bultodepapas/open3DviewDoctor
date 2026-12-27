"""Prepare a private workbench from verified derivatives. No original study files go to Blender."""

import json
import sys
from pathlib import Path

import numpy as np

from trasluz.core.hashing import sha256_file, verify_sidecar, write_sidecar

LAB = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(LAB), str(LAB / "v4")]
from round3_fit import clone, dump, input_view


def write(path, obj):
    dump(path, obj)
    write_sidecar(path)


def verified(path):
    verify_sidecar(path)
    return json.loads(path.read_text())


def plane_grid(image, matrix):
    m = np.asarray(matrix)
    r = m[:3, :3]
    if (
        m.shape != (4, 4)
        or not np.allclose(m[3], [0, 0, 0, 1])
        or not np.allclose(r.T @ r, np.eye(3), atol=1e-6)
        or np.linalg.det(r) < 0
    ):
        raise ValueError("A proper rigid transform is required")
    return np.linalg.solve(m, image.affine)


def stage(base, axial, prior, out):
    pose = verified(prior / "pose.json")
    for k, p in [("base", base), ("axial_fit", axial)]:
        if pose["registration_sha256"][k] != sha256_file(p / "registration.json"):
            raise ValueError("Changed input registry")
    for src, dest in [
        ("previous.npz", "v4.npz"),
        ("final.npz", "v5.npz"),
        ("combined.npz", "layered.npz"),
        ("anatomia.blend", "input.blend"),
        ("acquisition.json", "acquisition.json"),
    ]:
        clone(prior / src, out / dest)
    if verified(prior / "reopened.json")["hash"] != verify_sidecar(out / "input.blend"):
        raise ValueError("Unverified input scene")
    reg = json.loads((base / "registration.json").read_text())
    meta = verified(out / "acquisition.json")
    names = {"source": "Sagittal T2", "cross": "Coronal T2", "stir": "Sagittal STIR"}
    names.update(
        {
            k: "Axial T2 group " + k[2:]
            for k in reg["series"]
            if k.startswith("ax") and k[2:].isdigit()
        }
    )
    records = []
    for k, title in names.items():
        if k != "source" and not reg["series"][k]["accepted"]:
            continue
        image, matrix = input_view(base, reg, k)
        grid = plane_grid(image, matrix)
        if list(image.shape) != meta[k]["shape"] or not np.allclose(
            image.spacing, meta[k]["spacing"]
        ):
            raise ValueError("Changed grid")
        for i in range(image.shape[2]):
            a = grid.copy()
            a[:3, 3] += i * a[:3, 2]
            records.append(
                {
                    "key": k,
                    "name": title,
                    "k": i + 1,
                    "size": list(image.shape[:2]),
                    "matrix": a.tolist(),
                    "thickness": meta[k]["thickness_mm"],
                }
            )
    write(out / "planes.json", records)
    print(len(records), "registered cards", flush=True)


if __name__ == "__main__":
    stage(*map(Path, sys.argv[1:]))
