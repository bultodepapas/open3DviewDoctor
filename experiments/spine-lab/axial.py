"""A separate follow-up. Apply one continuous deformation across all adjacent surfaces."""

import json
import sys
from pathlib import Path

import numpy as np
from scipy import ndimage as nd
from surface import gradient_vote, read, save, transform

from trasluz.core.hashing import sha256_file, verify_sidecar
from trasluz.core.volume import load_nifti
from trasluz.mesh.surface import TriangleMesh
from trasluz.verify.image_edges import blur


def deform(meshes, images, gain):
    # Project reliable votes into the image plane. Use the same vector field on
    # adjacent structures, including those whose own profiles gave weak evidence.
    all_points = np.concatenate([m.points for m in meshes.values()])
    low = np.floor(all_points.min(0)) - 6
    shape = tuple(np.ceil(all_points.max(0) - low).astype(int) + 7)
    forces = np.zeros((4, *shape), dtype="f")
    for mesh in meshes.values():
        indices = np.rint(mesh.points - low).astype(int).T
        for im, mat in images:
            q = im.patient_to_index(transform(mat, mesh.points))
            if not np.any(np.all((q >= 0) & (q < np.array(im.shape)), axis=1)):
                continue
            vote, weight = gradient_vote(mesh, im, mat)
            normal = mesh.point_normals()
            axis = im.direction[:, int(np.argmax(im.spacing))] @ mat[:3, :3]
            plane = normal - (normal @ axis)[:, None] * axis
            for c in range(3):
                np.add.at(forces[c], tuple(indices), vote * plane[:, c])
            np.add.at(forces[3], tuple(indices), weight)
    for c in range(4):
        nd.gaussian_filter(forces[c], 1.25, output=forces[c])
    forces[:3] *= gain / (forces[3] + 0.025)
    vectors = forces[:3]
    vectors /= np.maximum(1, np.linalg.norm(vectors, axis=0) / 0.35)
    result = {}
    for key, m in meshes.items():
        offset = np.column_stack(
            [nd.map_coordinates(f, (m.points - low).T, order=1) for f in vectors]
        )
        result[key] = TriangleMesh(m.points + offset, m.triangles)
    return result


if __name__ == "__main__":
    base, out = map(Path, sys.argv[1:3])
    reg = json.loads((base / "registration.json").read_text())
    for name, digest in reg["inputs"].items():
        if sha256_file(base / name) != digest:
            raise ValueError("Image changed since registration")
    matching = json.loads((out / "sources.json").read_text())
    for fname in ("source.nii.gz", "native.nii.gz"):
        if reg["inputs"][fname] != matching[fname]:
            raise ValueError("Axial registration belongs to a different source")
    images = [
        (blur(load_nifti(base / (k + ".nii.gz"))), np.array(v["matrix"]))
        for k, v in reg["series"].items()
        if k.startswith("fit") and v["accepted"]
    ]
    if not images:
        raise ValueError("No accepted axial groups")
    verify_sidecar(out / "final.npz")
    gain = json.loads((out / "sculpt.json").read_text())["arguments"]["edge_gain"]
    parts = read(out / "final.npz")
    second = deform(parts, images, gain)
    save(out / "axial.npz", second, load_nifti(base / "source.nii.gz"))
    print(
        "Peak step",
        max(np.linalg.norm(m.points - parts[k].points, axis=1).max() for k, m in second.items()),
    )
