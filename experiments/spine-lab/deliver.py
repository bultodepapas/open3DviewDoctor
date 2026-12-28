"""Verify Blender coordinates, then publish a conservative, modelled GLB plus offline viewer."""

import json
import sys
from pathlib import Path

import numpy as np
from surface import read, save
from viewer.pack import pack

from trasluz.core.coords import gltf_m_to_lps_mm
from trasluz.core.hashing import verify_sidecar, write_sidecar
from trasluz.core.structures import State, Structure, Tier
from trasluz.core.volume import load_nifti
from trasluz.export import GlbStructure, read_glb, write_glb
from trasluz.mesh.surface import mesh_stats
from trasluz.segment.spine import names_of


def check(base, out):
    report = json.loads((out / "blender.json").read_text())
    if report["trials"][-1]["contacts"] or any(report["nonadjacent_self_contacts"].values()):
        raise ValueError("Intersections")
    source = load_nifti(base / "source.nii.gz")
    parts = read(out / "sculpted.npz")
    for key in ("native", "fusion", "anchored", "reference"):
        verify_sidecar(out / (key + ".npz"))
        if key == "reference":
            continue
        original = read(out / (key + ".npz"))
        chosen = report["trials"][-1]["recipes"]
        if parts.keys() != original.keys() or parts.keys() != chosen.keys():
            raise ValueError("Changed parts")
        for name, m in parts.items():
            if chosen[name] != key:
                continue
            stat = mesh_stats(m)
            if not stat.watertight or stat.signed_volume_mm3 <= 0:
                raise ValueError("Invalid candidate")
            if not np.array_equal(m.triangles, original[name].triangles):
                raise ValueError("Blender changed connectivity")
            if np.linalg.norm(m.points - original[name].points, axis=1).max() > 0.1201:
                raise ValueError("Blender exceeded displacement budget")
    save(out / "final.npz", parts, source)


def publish(base, out):
    verify_sidecar(out / "final.npz")
    parts = read(out / "final.npz")
    record = json.loads((out / "final.metrics.json").read_text())
    from trasluz.core.hashing import sha256_file

    report = json.loads((out / "inspected.json").read_text())
    if (
        report["digest"] != record["digest"]
        or report["intersections"]
        or any(report["self"].values())
    ):
        raise ValueError("Mesh inspection failed")
    if record["digest"] != sha256_file(out / "final.npz") or record["conflict_voxels"]:
        raise ValueError("Score or overlap check failed")
    meta = json.loads((base / "mesh/meshes.json").read_text())
    structures = {
        s["structure"]["key"]: Structure.model_validate(s["structure"]) for s in meta["meshes"]
    }
    labels = load_nifti(base / "native.nii.gz").data
    clipped = {int(v) for axis in range(3) for v in np.unique(labels.take([0, -1], axis=axis)) if v}
    names = names_of(set(np.unique(labels)))
    partial = {names[label] for label in clipped}
    with np.load(out / "final.npz", allow_pickle=False) as z:
        shown = [
            GlbStructure(
                structures[k],
                m,
                Tier.C,
                State.CARE,
                partial=k in partial or bool((z[k + "__s"] == 2).any()),
                mesh_facts={"origin": "experimental, modelled", "level": "estimate"},
            )
            for k, m in parts.items()
        ]
    glb = out / "columna.glb"
    write_glb(shown, glb, asset_extras={"experimental": True, "use": "Educational estimates only"})
    nodes, _ = read_glb(glb)
    if nodes.keys() != parts.keys():
        raise ValueError("GLB part set differs")
    for k, m in parts.items():
        actual = gltf_m_to_lps_mm(nodes[k].points)
        if (
            not np.array_equal(nodes[k].triangles, m.triangles)
            or np.max(np.abs(actual - m.points)) > 0.0001
        ):
            raise ValueError("GLB round trip failed")
    write_sidecar(glb)
    pack(out / "reference.npz", out / "final.npz", out / "comparar.html")
    write_sidecar(out / "comparar.html")


if __name__ == "__main__":
    {"check": check, "publish": publish}[sys.argv[1]](*map(Path, sys.argv[2:]))
