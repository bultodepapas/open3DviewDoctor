"""Freeze and verify an offline display package, including the native-grid edit audit."""

import base64
import gzip
import json
import sys

import numpy as np
from canonical import document, folder, match_mesh, put, sealed, states, surfaces
from web14 import bindings

from trasluz.core.structures import StructureTable
from trasluz.core.volume import load_nifti
from trasluz.export import read_glb
from trasluz.mesh.voxelise import revoxelise, volume_limit


def voxel_changes(out, main, lineage):
    """Compare two displays on the immutable grid. The label map remains authoritative."""
    if not lineage.get("display_repairs"):
        return {}
    raw = out / "reference-display.npz"
    if sealed(raw) != lineage["original_assembly"]:
        raise ValueError("Unbound display")
    original = surfaces(raw)
    grid = load_nifti(out / "labels.nii.gz")
    table = StructureTable.model_validate(document(out / "structures.json"))
    summary = {}
    for key in main:
        a, b = original[key], main[key]
        if not np.array_equal(a.triangles, b.triangles):
            raise ValueError("Changed triangles")
        if key not in lineage["display_repairs"]:
            if not np.array_equal(a.points, b.points):
                raise ValueError("Unrecorded edit")
            continue
        movement = np.linalg.norm(a.points - b.points, axis=1)
        info = lineage["display_repairs"][key]
        if (
            np.count_nonzero(movement) != info["moved_vertices"]
            or abs(movement.max() - info["max_mm"]) > 1e-10
        ):
            raise ValueError("Unexpected motion")
        truth = grid.data == table.by_key(key).label
        before = revoxelise(a, grid)
        after = revoxelise(b, grid)
        n = int(truth.sum())
        if not n:
            raise ValueError("Empty label")
        summary[key] = {
            "centres_changed": int(np.count_nonzero(before != after)),
            "label_count": n,
            "mask_disagreements_before": int(np.count_nonzero(before != truth)),
            "mask_disagreements_after": int(np.count_nonzero(after != truth)),
            "display_count_change_fraction": float(after.sum() - float(before.sum())) / n,
            "volume_limit_fraction": volume_limit(truth),
        }
    return summary


def verify(out):
    guide, views = states(out)
    lineage = document(out / "lineage.json")
    frozen = document(out / "reopened.json")
    checked = document(out / "contacts.json")
    exported = document(out / "export.json")
    primary = views[0]
    files = {
        name: sealed(out / name)
        for name in [
            *frozen["inputs"],
            "reopened.json",
            "export.json",
            "anatomia.blend",
            "anatomia.glb",
            "viewer.html",
            "web-inputs.json",
            "packed.txt",
            "cuts.txt",
        ]
    }
    if (
        frozen["hash"] != files["anatomia.blend"]
        or exported["hash"] != files["anatomia.glb"]
        or exported["source"] != frozen["hash"]
        or exported["assembly"] != files["assembly.npz"]
        or not frozen["intersections"]["passed"]
        or not checked["passed"]
    ):
        raise ValueError("Unverified package")
    for link in [frozen["inputs"], checked["inputs"], document(out / "web-inputs.json")]:
        if any(files[k] != v for k, v in link.items()):
            raise ValueError("Stale package")
    if document(out / "web-inputs.json") != bindings(out):
        raise ValueError("Stale projection")
    for key in ("labels.nii.gz", "structures.json"):
        if files[key] != lineage["sha256"]["segment/" + key]:
            raise ValueError("Voxel reference changed")
    for number, (view, result) in enumerate(zip(views, checked["states"], strict=True)):
        if (
            not result["passed"]
            or result["failures"]
            or result["parts"].keys() != view.keys()
            or frozen["intersections"]["states"][str(number) + "-1"] != len(view)
        ):
            raise ValueError("Unverified model")
    read, _ = read_glb(out / "anatomia.glb")
    if read.keys() != primary.keys():
        raise ValueError("GLB coverage")
    for k, m in primary.items():
        match_mesh(m, read[k])
        d = guide["parts"][k]
        if d["tier"] != read[k].extras["tier"] or d["state"] != read[k].extras["state"]:
            raise ValueError("GLB provenance")
    viewer = (out / "viewer.html").read_bytes()
    if any((out / n).read_bytes() not in viewer for n in ("packed.txt", "cuts.txt")):
        raise ValueError("Viewer not bound to assembled geometry")
    parts = document(out / "packed.txt")["parts"]
    if parts.keys() != set().union(*views):
        raise ValueError("Wrong geometry inventory")
    for k, d in parts.items():
        choices = [v[k] for v in views if k in v]
        buffers = [d, *d.get("endpoints", [])]
        for i, m in enumerate(choices):
            ep = buffers[min(i, len(buffers) - 1)]
            raw = gzip.decompress(base64.b64decode(ep["data"]))
            if (
                ep["n"] != len(m.points)
                or raw != m.points.astype("<f4").tobytes() + m.triangles.astype("<u4").tobytes()
            ):
                raise ValueError("Mesh in viewer changed " + k)
    cards = json.loads(gzip.decompress(base64.b64decode((out / "cuts.txt").read_bytes())))
    seen = [set() for view in views]
    for card in cards:
        if not card["accepted"]:
            if card.keys() & {"inv", "plane", "matrix", "lines"}:
                raise ValueError("Unregistered image with geometric overlay")
            continue
        for i, view in enumerate(views):
            for k, options in card["lines"].items():
                if k in view and options[min(i, len(options) - 1)]:
                    seen[i].add(k)
    linked = sum(c["accepted"] for c in cards)
    if linked != frozen["planes"] or len(cards) - linked != frozen["unlinked"]:
        raise ValueError("Card mismatch")
    audit = voxel_changes(out, primary, lineage)
    if any(a["centres_changed"] for a in audit.values()):
        raise ValueError("Local repair changed voxel centre membership")
    if (out / "section-review.json").exists():
        review = document(out / "section-review.json")
        if (
            review["glb"] != files["anatomia.glb"]
            or review["baseline"] != lineage["original_assembly"]
            or review["registration"] != files["registration.json"]
        ):
            raise ValueError("Unbound section check")
        files["section-review.json"] = sealed(out / "section-review.json")
    for name in (
        "portrait.png",
        "fit.png",
        "old.png",
        "close.png",
        "side.png",
        "index.html",
        "reference-display.npz",
    ):
        if (out / name).is_file():
            files[name] = sealed(out / name)
    return {
        "edition": "V14",
        "default": "anatomia.blend",
        "viewer": "viewer.html",
        "voxel_reference": ["labels.nii.gz", "structures.json"],
        "measured_context": False,
        "pipeline_keys": list(lineage["parts"]),
        "inferred_context": lineage["context"],
        "registered": linked,
        "unlinked": len(cards) - linked,
        "no_sections": [sorted(v.keys() - keys) for v, keys in zip(views, seen, strict=True)],
        "repair_audit": audit,
        "files": files,
    }


if __name__ == "__main__":
    out = folder(sys.argv[1])
    manifest = verify(out)
    if (out / "manifest.json").exists():
        if manifest != document(out / "manifest.json"):
            raise ValueError("Package differs from publication")
    else:
        put(out / "manifest.json", manifest)
    print("Verified", len(manifest["files"]), "files. Missing sections", manifest["no_sections"])
    print(
        "Changed voxel centres",
        sum(v["centres_changed"] for v in manifest["repair_audit"].values()),
    )
