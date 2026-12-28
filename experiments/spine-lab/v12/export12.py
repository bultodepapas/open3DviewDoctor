"""Create a geometry-only GLB after verifying the saved scene."""

import json
import struct
import sys
import tempfile
from pathlib import Path

import numpy as np
from stage12 import document, folder, put, sealed, surfaces

from trasluz.core.coords import gltf_m_to_lps_mm, lps_direction_to_gltf, lps_mm_to_gltf_m
from trasluz.core.hashing import write_sidecar
from trasluz.core.structures import State, Structure, Tier
from trasluz.export import GlbStructure, read_glb, write_glb
from trasluz.export.glb import _FLOAT, _UINT, _add, _container, _extras, _material


def append_sheets(raw, items):
    size = struct.unpack_from("<I", raw, 12)[0]
    doc = json.loads(raw[20 : 20 + size])
    binary = bytearray(raw[28 + size :])
    for item in items:
        m = item.mesh
        name = item.structure.key
        i = len(doc["nodes"])
        pts = lps_mm_to_gltf_m(m.points).astype("<f4")
        normals = lps_direction_to_gltf(m.point_normals()).astype("<f4")
        v = _add(doc, binary, pts, _FLOAT, bounds=True)
        n = _add(doc, binary, normals, _FLOAT)
        f = _add(doc, binary, m.triangles.reshape(-1, 1).astype("<u4"), _UINT, elements=True)
        doc["materials"].append({**_material(item.structure), "doubleSided": True})
        primitive = {
            "attributes": {"POSITION": v, "NORMAL": n},
            "indices": f,
            "material": i,
            "mode": 4,
        }
        doc["meshes"].append({"name": name, "primitives": [primitive]})
        doc["nodes"].append({"name": name, "mesh": i, "extras": _extras(item)})
        doc["scenes"][0]["nodes"].append(i)
    doc["buffers"][0]["byteLength"] = len(binary)
    return _container(doc, bytes(binary))


def export(out):
    checked = document(out / "reopened.json")
    guide = document(out / "guide.json")
    if not checked["intersections"]["passed"] or checked["hash"] != sealed(out / "anatomia.blend"):
        raise ValueError("Blender verification required")
    for name in ("guide.json", "assembly.npz"):
        if sealed(out / name) != checked["inputs"][name]:
            raise ValueError("Scene input changed")
    parts = surfaces(out / "assembly.npz")
    items = []
    for i, (k, m) in enumerate(parts.items()):
        d = guide["parts"][k]
        st = Structure(
            label=10000 + i,
            key=k,
            clinical_name=k,
            name_en=d["label"],
            name_es=d["label"],
            side=None,
            group=d["layer"],
            colour=tuple(round(x * 255) for x in d["color"]),
            model="V12 · " + d["scope"],
        )
        items.append(
            GlbStructure(
                st,
                m,
                Tier.C,
                State.CARE,
                partial=d["clipped"],
                mesh_facts={
                    "origin": "modelled",
                    "experimental": True,
                    "partial": d["clipped"],
                    "scope": d["scope"],
                    "open": d["open"],
                    "inferred_interface": d["kind"] == "interface",
                },
            )
        )
    path = out / "anatomia.glb"
    if path.exists() or path.is_symlink():
        raise FileExistsError(path.name)
    solids = [i for i in items if not i.mesh_facts["open"]]
    sheets = [i for i in items if i.mesh_facts["open"]]
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        temp = Path(tmp) / "solids.glb"
        write_glb(
            solids,
            temp,
            asset_extras={
                "experimental": True,
                "use": "Partial estimates. Junctions inferred. No clinical validation.",
            },
        )
        encoded = append_sheets(temp.read_bytes(), sheets)
        with path.open("xb") as f:
            f.write(encoded)
    read, _ = read_glb(path)
    if read.keys() != parts.keys():
        raise ValueError("Part inventory mismatch")
    err = {}
    for k, m in parts.items():
        delta = np.linalg.norm(gltf_m_to_lps_mm(read[k].points) - m.points, axis=1)
        if not np.array_equal(m.triangles, read[k].triangles) or not np.all(delta < 0.0001):
            raise ValueError("GLB round trip")
        err[k] = float(delta.max())
    put(out / "export.json", {"hash": write_sidecar(path), "errors_mm": err})
    print("GLB verified", len(parts), max(err.values()))


if __name__ == "__main__":
    export(folder(sys.argv[1]))
