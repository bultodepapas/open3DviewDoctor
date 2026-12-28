"""Publish only after Blender has checked the layered mesh set. No pixels inside GLB."""

import json
import sys
from pathlib import Path

import numpy as np
from anatomy import identify
from soft import NAMES
from surface import read

from trasluz.core.coords import gltf_m_to_lps_mm
from trasluz.core.hashing import verify_sidecar, write_sidecar
from trasluz.core.structures import State, Structure, Tier
from trasluz.core.volume import load_nifti
from trasluz.export import GlbStructure, read_glb, write_glb
from trasluz.mesh.surface import mesh_stats


def export(base, out):
    path = out / "combined.npz"
    bvh = json.loads((out / "inspection_all.json").read_text())
    opened = json.loads((out / "reopened.json").read_text())
    if (
        bvh["digest"] != verify_sidecar(path)
        or bvh["intersections"]
        or any(bvh["self_contacts"].values())
    ):
        raise ValueError("Unchecked or intersecting parts")
    if opened["hash"] != verify_sidecar(out / "anatomia.blend"):
        raise ValueError("Blender scene changed")
    m = json.loads((base / "mesh/meshes.json").read_text())["meshes"]
    table = {r["structure"]["key"]: Structure.model_validate(r["structure"]) for r in m}
    parts = read(path)
    if len(parts) != opened["parts"]:
        raise ValueError("Part count changed")
    main = load_nifti(base / "source.nii.gz")
    items = []
    for i, (key, mesh) in enumerate(parts.items()):
        info = mesh_stats(mesh)
        if not info.watertight or info.signed_volume_mm3 <= 0:
            raise ValueError("Geometry failure")
        native = (
            key in table
            and not key.startswith(("autochthon_", "iliopsoas_"))
            and key not in ("aorta", "inferior_vena_cava")
        )
        if native:
            st = table[key]
        else:
            _, name, group = identify(key)
            letter = key.split("_")[-1]
            english = NAMES[int(letter)] if key.startswith("ax") else key
            side = next((s for s in ["left", "right"] if english.endswith(s)), None)
            st = Structure(
                label=10000 + i,
                key=key,
                clinical_name=english,
                name_en=english.replace("_", " "),
                name_es=name,
                side=side,
                group=group,
                colour={"muscle": (171, 77, 62), "artery": (190, 48, 45), "vein": (55, 100, 138)}[
                    group
                ],
                model="MuscleMap 1.4 consensus"
                if key.startswith("ax")
                else "TotalSegmentator total_mr",
            )
        q = main.patient_to_index(mesh.points)
        partial = not native or bool(((q <= 0.5) | (q >= np.asarray(main.shape) - 1.5)).any())
        items.append(
            GlbStructure(
                st,
                mesh,
                Tier.C,
                State.CARE,
                partial=partial,
                mesh_facts={"origin": "modelled", "experimental": True, "partial": partial},
            )
        )
    glb = out / "anatomia.glb"
    write_glb(
        items,
        glb,
        asset_extras={"experimental": True, "use": "Educational estimates, partial coverage"},
    )
    loaded, _ = read_glb(glb)
    if loaded.keys() != parts.keys():
        raise ValueError("Part set changed")
    for key, original in parts.items():
        node = loaded[key]
        if (
            not np.array_equal(node.triangles, original.triangles)
            or np.max(abs(gltf_m_to_lps_mm(node.points) - original.points)) > 0.0001
        ):
            raise ValueError("Coordinates changed")
    write_sidecar(glb)
    print("GLB verified", len(loaded), sum(len(m.triangles) for m in parts.values()))


if __name__ == "__main__":
    export(*map(Path, sys.argv[1:]))
