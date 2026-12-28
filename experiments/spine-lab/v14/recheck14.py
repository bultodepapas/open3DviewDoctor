"""Compare the exported GLB against frozen display meshes on accepted native MR sections."""

import sys
from collections import Counter
from pathlib import Path

import numpy as np
from canonical import document, folder, match_mesh, put, sealed, surfaces
from compare14 import paired_review

from trasluz.bench.case import View
from trasluz.core.coords import gltf_m_to_lps_mm
from trasluz.core.volume import load_nifti
from trasluz.export import read_glb
from trasluz.fuse.register import Registration
from trasluz.mesh import TriangleMesh


def recheck(out, volumes):
    source = document(out / "lineage.json")
    guide = document(out / "guide.json")
    stacks = document(out / "registration.json")["stacks"]
    if sealed(out / "reference-display.npz") != source["original_assembly"]:
        raise ValueError("Wrong comparison surface")
    glb = sealed(out / "anatomia.glb")
    if (
        glb != document(out / "export.json")["hash"]
        or sealed(out / "assembly.npz") != guide["assembly"]
    ):
        raise ValueError("Unbound export")
    checked = surfaces(out / "assembly.npz")
    reference = surfaces(out / "reference-display.npz")
    nodes, _ = read_glb(out / "anatomia.glb")
    repaired = {}
    for k in source["display_repairs"]:
        match_mesh(checked[k], nodes[k])
        repaired[k] = TriangleMesh(gltf_m_to_lps_mm(nodes[k].points), nodes[k].triangles)
    results = {}
    for name, meta in stacks.items():
        if not meta["accepted"]:
            continue
        if not name.isidentifier():
            raise ValueError("Bad volume name")
        path = volumes / (name + ".nii.gz")
        if sealed(path) != meta["hash"]:
            raise ValueError("Volume changed")
        image = load_nifti(path)
        empty = image.with_data(np.broadcast_to(np.uint8(0), image.shape))
        view = View(name, image, empty, sequence=meta["seq"], thickness_mm=meta["thickness"])
        pose = Registration(
            np.asarray(meta["matrix"]),
            True,
            meta["reason"],
            meta.get("disagreement", 0),
            meta.get("shift", 0),
            meta.get("angle", 0),
        )
        if view.image.shape[view.axis] != meta["planes"]:
            raise ValueError("Axis mismatch")
        results[name] = {k: paired_review(view, pose, m, reference[k]) for k, m in repaired.items()}
    summary = Counter(row["result"] for rows in results.values() for row in rows.values())
    put(
        out / "section-review.json",
        {
            "glb": glb,
            "baseline": source["original_assembly"],
            "registration": sealed(out / "registration.json"),
            "summary": dict(summary),
            "results": results,
        },
    )
    print(summary)


if __name__ == "__main__":
    recheck(folder(sys.argv[1]), Path(sys.argv[2]))
