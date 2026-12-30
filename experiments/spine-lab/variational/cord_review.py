"""Check a finished Cord 22 pair against its sources and write a local review note."""

import argparse
import os
from pathlib import Path

import cord_local as lab
import numpy as np
from inputs import exported_precision, registered
from reference import document, sealed, surfaces

from trasluz.core.coords import gltf_m_to_lps_mm
from trasluz.core.hashing import write_sidecar
from trasluz.export.glb import read_glb
from trasluz.mesh import TriangleMesh


def decision(selection):
    if selection["edit"]["changed_vertices"]:
        return (
            "The solver adjusted a supported part of the surface. All locked vertices stayed fixed."
        )
    reason = "No supported patch passed the edit rules."
    if selection["registration_veto"]:
        reason = "A shift between images could explain the proposed motion."
    elif selection["rejections"]:
        reason = "The proposed changes failed the geometry or mask checks."
    return "The solver kept the starting surface unchanged. " + reason


def check_field(before, after, selection, fields):
    """Verify what was actually exported, including the zero update."""
    movement = fields["applied"]
    permitted = fields["allowed"]
    changed = np.any(movement != 0, axis=1)
    expected = exported_precision(
        TriangleMesh(before.points + selection["factor"] * fields["proposed"], before.triangles)
    )
    if (
        np.any(permitted & fields["locked"])
        or np.any(changed & ~permitted)
        or np.count_nonzero(changed) != selection["edit"]["changed_vertices"]
        or not np.array_equal(after.triangles, before.triangles)
        or not np.array_equal(after.points, expected.points)
        or not np.array_equal(movement, after.points - before.points)
    ):
        raise ValueError("The saved adjustments do not reproduce the exported surface")


def check_card(image, meta, pixels, corners):
    """Reverse the world transform of all four pixel edges and check native intensities."""
    x, y = meta["begin"]
    a, b = meta["end"]
    k = meta["plane"]
    low, high = meta["window"]
    expected = np.clip((image.data[x:a, y:b, k].T.astype(float) - low) / (high - low), 0, 1)
    indices = image.patient_to_index(np.asarray(corners) * 1000)
    boundary = np.array([[x, y, k], [a, y, k], [a, b, k], [x, b, k]]) - [0.5, 0.5, 0]
    if not np.array_equal(expected.astype("f"), pixels) or not np.allclose(
        indices, boundary, rtol=0, atol=1e-6
    ):
        raise ValueError("Changed source crop or plane")


def review(gold, volumes, parent, out):
    lab.private_output(out)
    sealed(out / "checked.json")
    lab.verify(out)
    audit = document(out / "audit.json")
    if audit["inputs"] != lab.sources(gold, volumes, parent):
        raise ValueError("Unmatched sources")
    before = exported_precision(surfaces(gold / "assembly.npz")[lab.CORD])
    nodes, _ = read_glb(out / "context/model.glb")
    context, _, _ = lab.context_layers(parent)
    if nodes.keys() != context.keys() | {lab.CORD}:
        raise ValueError("Changed scene inventory")
    for key, mesh in context.items():
        if not np.array_equal(
            gltf_m_to_lps_mm(nodes[key].points), mesh.points
        ) or not np.array_equal(nodes[key].triangles, mesh.triangles):
            raise ValueError("Changed context surface")
    node = nodes[lab.CORD]
    after = TriangleMesh(gltf_m_to_lps_mm(node.points), node.triangles)
    with np.load(out / "fields.npz", allow_pickle=False) as fields:
        check_field(before, after, audit["selection"], fields)
    _, local = registered(gold / "parent.json", volumes, [c["series"] for c in audit["cards"]])
    plan = document(out / "cord/plan.json")
    cards = []
    for i, meta in enumerate(audit["cards"]):
        name = meta["series"]
        pixels = np.load(out / f"cord/card{i}.npy", allow_pickle=False)
        check_card(local[name][0], meta, pixels, plan["cards"][i])
        cards.append(f"- **Source slice {i + 1}** uses the registered `{name}` stack.")
    note = f"""# Spinal cord · Cord 22

{decision(audit["selection"])}

This is an experimental partial surface. Its ends mark the limits of the illustration.
The shape cannot establish a clinical finding. The original labels and reference remain unchanged.

## View in Blender

1. Open [the close-up](cord/scene.blend). The pale yellow object is `spinal_cord`.
   Switch among the four camera views with frames 1–4. Orbit to inspect the mesh.
2. For a slice comparison, expand **Image references** in the Outliner. Enable the
   collection in the viewport using its monitor icon. In Material Preview, show one
   source slice at a time and toggle the cord collection to compare.
3. Open [the spine view](context/scene.blend) for context. Toggle surrounding groups
   in the Outliner. Amber paths, when visible, are illustrative guides only.

## Image references

{chr(10).join(cards)}

Each rectangle uses the original pixel grid with local brightness and contrast scaling.
The stored reference crops, pixel boundaries and registered planes were checked against
their source arrays. The same cord mesh appears in both scenes. The spine and guide
meshes were checked against their previous export.

Keep both scenes, the cropped images and these notes private. Use Save As for edits.
"""
    path = out / "review.md"
    if path.exists():
        digest = sealed(path)
        if path.read_text(encoding="utf-8") != note:
            raise ValueError("Different review note")
        return digest
    with path.open("x", encoding="utf-8") as f:
        f.write(note)
    return write_sidecar(path)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("gold", "volumes", "parent", "out"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    review(args.gold, args.volumes, args.parent, args.out)
