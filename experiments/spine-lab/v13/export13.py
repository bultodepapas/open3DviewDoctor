"""Create a geometry-only GLB after verifying the saved scene."""

import sys
import tempfile
from pathlib import Path

import numpy as np
from prepare13 import document, folder, put, sealed, surfaces

# isort: split
from export12 import append_sheets

from trasluz.core.coords import gltf_m_to_lps_mm
from trasluz.core.hashing import write_sidecar
from trasluz.core.structures import State, Structure, Tier
from trasluz.export import GlbStructure, read_glb, write_glb


def export(out, inferred):
    checked = document(out / "reopened.json")
    guide = document(out / "guide.json")
    if not checked["intersections"]["passed"] or checked["hash"] != sealed(out / "anatomia.blend"):
        raise ValueError("Blender verification required")
    for name in ("guide.json", "assembly.npz"):
        if sealed(out / name) != checked["inputs"][name]:
            raise ValueError("Scene input changed")
    parts = surfaces(out / "assembly.npz")
    if inferred:
        if sealed(out / "envelope.npz") != checked["inputs"]["envelope.npz"]:
            raise ValueError("Envelope changed")
        parts.update(surfaces(out / "envelope.npz"))
    items = []
    for i, (k, m) in enumerate(parts.items()):
        d = guide["parts"][k]
        extended = bool(inferred and d["kind"] == "disc")
        if extended:
            d["scope"] = "Inferred disc and attachment envelope"
            d["label"] += " · illustrated attachment"
        st = Structure(
            label=10000 + i,
            key=k,
            clinical_name=k,
            name_en=d["label"],
            name_es=d["label"],
            side=None,
            group=d["layer"],
            colour=tuple(round(x * 255) for x in d["color"]),
            model="V13 · " + d["scope"],
        )
        items.append(
            GlbStructure(
                st,
                m,
                Tier.D if extended else Tier.C,
                State.CARE,
                partial=d["clipped"],
                mesh_facts={
                    "origin": "inferred" if extended else "modelled",
                    "experimental": True,
                    "partial": d["clipped"],
                    "scope": d["scope"],
                    "open": d["open"],
                    "inferred_interface": extended,
                },
            )
        )
    path = out / ("anatomia.glb" if inferred else "reviewed.glb")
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
                "use": "Experimental surfaces for visualization only.",
                "inferred_attachments": bool(inferred),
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
    put(
        out / ("export.json" if inferred else "reviewed.json"),
        {"hash": write_sidecar(path), "errors_mm": err},
    )
    print("GLB verified", len(parts), max(err.values()))


if __name__ == "__main__":
    for flag in (True, False):
        export(folder(sys.argv[1]), flag)
