"""Build a two-pass review scene and check it after reopening with scripts disabled."""

import json
import os
import re
import sys
import tempfile
from pathlib import Path

import bpy
import numpy as np

LAB = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(LAB / "transfer10"), str(LAB / "v6")]
from validate_scene import geometry, sha, world

from studio import (
    TOLERANCE_MM,
    add_card,
    checked,
    drive,
    inspect_cards,
    layout,
    load_parts,
    material,
    set_control,
)

PASS_KEY = "Pass 2"
MIX = "V11_mix"
MOTION = "V11_motion_mm"
PALETTE = "V11 displacement"
LAYERS = {
    "bone": "Bone",
    "disc": "Discs",
    "cartilage": "Cartilage",
    "muscle": "Muscle context",
    "artery": "Arterial context",
    "vein": "Venous context",
    "nervous": "Canal and neural context",
}
START = """V11   /   TWO-PASS SURFACE REVIEW

Keep this file and the packed images private. Edit a copy.
No scripts or external images are required.

Scene Properties > Custom Properties
  V11_mix    0 = Pass 1 model.  1 = Pass 2 model (saved position).
  MR_card    0 hides the MRI. Select a number from the list below.

Review protocol
  1. Set V11_mix to 0. Isolate a part in the Outliner and inspect its
     outline against a source plane in Solid shading with Texture colour.
  2. Keep the camera, part and plane fixed. Switch V11_mix to 1.
     Toggle back to 0 to test whether the proposed correction helps.
  3. Check adjacent planes and a second orientation where available.
     Record disagreement or incomplete coverage before accepting any edit.
  4. Use Solid shading with Attribute colour to find changed regions.
     Slate = stationary, teal = half the scene peak and gold = scene peak.
     Return to Texture colour to see the MRI. Planes never appear in renders.

Each part carries a V11_motion_mm point attribute for the difference between
passes. The peak is the largest displacement among matched vertex indices.
These values describe an edit. They do not estimate anatomical error.
Context surfaces may be incomplete. Display colours carry no density data.
Packed images are display derivatives. Coordinates are LPS with one Blender
unit per metre. The user interface displays millimetres.

Only the two endpoints and the midpoint are checked after saving.
Read reopened.json for triangle contacts. The checks do not establish
anatomical accuracy, containment, tissue contact or clinical findings.
"""


def colour_field(distances, peak):
    t = distances / peak if peak > 0 else np.zeros_like(distances)
    stops = np.array([[65, 80, 97], [48, 208, 195], [255, 196, 90]], dtype=float) / 255
    rgb = np.stack([np.interp(t, [0, 0.5, 1], channel) for channel in stops.T], axis=1)
    # Use linear float channels to avoid two approximate colour-space conversions.
    linear = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    return np.column_stack([linear, np.ones(len(t))]).astype("f")


def add_part(scene, layer, key, item, part, motion, peak):
    a, b, faces = part
    color = np.asarray(item["color"], float)
    if color.shape != (3,) or not np.all((color >= 0) & (color <= 1)):
        raise ValueError("Expected sRGB in [0,1]")
    rgb = np.where(color <= 0.04045, color / 12.92, ((color + 0.055) / 1.055) ** 2.4)
    mat = material(key)
    mat.diffuse_color = (*rgb, 1)
    shader = mat.node_tree.nodes["Principled BSDF"]
    shader.inputs["Base Color"].default_value = (*rgb, 1)
    shader.inputs["Roughness"].default_value = 0.58
    mesh = bpy.data.meshes.new(key)
    mesh.from_pydata((a / 1000).tolist(), [], faces.tolist(), shade_flat=False)
    mesh.update()
    if mesh.validate():
        raise ValueError(f"Invalid mesh: {key}")
    mesh.materials.append(mat)
    ob = bpy.data.objects.new(key, mesh)
    layer.objects.link(ob)
    ob["Part"] = key
    ob["Label"] = item["label"]
    ob["Kind"] = item["kind"]
    ob["Maximum indexed motion (mm)"] = float(motion.max())
    ob["Peak vertex index"] = int(motion.argmax()) if motion.any() else -1
    if "clipped" in item:
        ob["At field boundary"] = bool(item["clipped"])
    ob.shape_key_add(name="Basis", from_mix=False)
    candidate = ob.shape_key_add(name=PASS_KEY, from_mix=False)
    coords = np.empty(a.shape, "f")
    mesh.vertices.foreach_get("co", coords.ravel())
    moved = motion > 0
    coords[moved] = b[moved] / 1000
    candidate.data.foreach_set("co", coords.ravel())
    candidate.value = scene[MIX]
    drive(scene, candidate, "value", MIX, "setting")
    # Avoid the tiny midpoint error produced by Blender's default Bezier remapping.
    curve = mesh.shape_keys.animation_data.drivers[0]
    for point in curve.keyframe_points:
        point.interpolation = "LINEAR"
    curve.update()
    field = mesh.attributes.new(MOTION, "FLOAT", "POINT")
    field.data.foreach_set("value", motion.astype("f"))
    tint = mesh.color_attributes.new(PALETTE, "FLOAT_COLOR", "POINT")
    tint.data.foreach_set("color", colour_field(motion, peak).ravel())
    mesh.color_attributes.active_color = tint
    mesh.update()


def assemble(guide, parts, motions, peak, notes):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.name = "V11 · Two-pass review"
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0
    scene.unit_settings.length_unit = "MILLIMETERS"
    scene[MIX] = 1.0
    scene.id_properties_ui(MIX).update(min=0.0, max=1.0, description="0 Pass 1, 1 Pass 2")
    scene["MR_card"] = 0
    scene.id_properties_ui("MR_card").update(
        min=0, max=len(guide["cards"]), description="0 hides images. See START HERE for the index."
    )
    scene["Scene motion peak (mm)"] = peak
    layers = {}
    for key, item in guide["parts"].items():
        title = LAYERS.get(item["kind"], "Other context")
        if title not in layers:
            layers[title] = bpy.data.collections.new(title)
            scene.collection.children.link(layers[title])
        add_part(scene, layers[title], key, item, parts[key], motions[key], peak)
    layer = bpy.data.collections.new("Reference planes · MR_card")
    scene.collection.children.link(layer)
    for i, row in enumerate(guide["cards"], 1):
        add_card(scene, layer, i, row)
    text = bpy.data.texts.new("START HERE")
    text.write(notes)
    text.use_fake_user = True
    layout(scene, parts)
    scene.update_tag()
    bpy.context.view_layer.update()


def inspect_mix(scene, parts, value):
    deps = set_control(scene, MIX, value)
    evaluated, errors = {}, {}
    for ob in scene.objects:
        if "Part" not in ob:
            continue
        key = ob["Part"]
        a, b, faces = parts[key]
        keys = ob.data.shape_keys.evaluated_get(deps).key_blocks
        if list(keys.keys()) != ["Basis", PASS_KEY] or keys[1].value != value:
            raise ValueError(f"Shape key mismatch at mix {value}")
        coords = world(ob, deps)
        mesh = ob.evaluated_get(deps).data
        if len(mesh.loops) != faces.size or len(mesh.polygons) != len(faces):
            raise ValueError("Triangle count changed")
        actual = np.empty_like(faces)
        mesh.loops.foreach_get("vertex_index", actual.ravel())
        if coords.shape != a.shape or not np.array_equal(actual, faces):
            raise ValueError("Topology changed")
        expected = a + value * (b - a)
        error = float(np.linalg.norm(coords - expected, axis=1).max())
        if not np.isfinite(error) or error > TOLERANCE_MM:
            raise ValueError(f"Coordinate mismatch for {key}")
        errors[key] = error
        evaluated[key] = (coords, actual)
    if set(evaluated) != set(parts):
        raise ValueError("Missing parts")
    print("Checking triangle contacts at mix", value, flush=True)
    return {**geometry(evaluated), "max_vertex_mm": max(errors.values()), "errors_mm": errors}


def inspect_motion(scene, motions, peak):
    for ob in scene.objects:
        if "Part" not in ob:
            continue
        motion = motions[ob["Part"]]
        field = np.empty(len(motion), "f")
        ob.data.attributes[MOTION].data.foreach_get("value", field)
        if not np.array_equal(field, motion.astype("f")):
            raise ValueError("Motion field changed")
        tint = np.empty((len(motion), 4), "f")
        ob.data.color_attributes[PALETTE].data.foreach_get("color", tint.ravel())
        if not np.array_equal(tint, colour_field(motion, peak)):
            raise ValueError("Motion colours changed")


def reopen(path, guide, parts, motions, peak, inputs, notes):
    digest = sha(path)
    bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=True, use_scripts=False)
    scene = bpy.context.scene
    rows = guide["cards"]
    if (
        scene[MIX] != 1.0
        or scene["MR_card"] != 0
        or scene.unit_settings.system != "METRIC"
        or scene.unit_settings.scale_length != 1
        or scene.unit_settings.length_unit != "MILLIMETERS"
        or len(scene.objects) != len(parts) + len(rows)
        or bpy.data.texts["START HERE"].as_string() != notes
    ):
        raise ValueError("Unexpected scene defaults")
    inspect_motion(scene, motions, peak)
    card_error = inspect_cards(scene, rows, inputs)
    mixes = {str(v): inspect_mix(scene, parts, v) for v in (0.0, 0.5, 1.0)}
    collisions = any(not row["passed"] for row in mixes.values())
    if digest != sha(path) or any(checked(k) != v for k, v in inputs.items()):
        raise ValueError("Inputs or project changed during review")
    return {
        "blender": bpy.app.version_string,
        "hash": digest,
        "inputs": inputs,
        "parts": len(parts),
        "planes": len(rows),
        "max_card_mm": card_error,
        "max_vertex_mm": max(row["max_vertex_mm"] for row in mixes.values()),
        "tolerance_mm": TOLERANCE_MM,
        "topology_verified": True,
        "packed_images_verified": len(rows),
        "mixes": mixes,
        "passes": {"1": "baseline.npz", "2": "candidate.npz"},
        "peak_motion_mm": peak,
        "changed_parts": [k for k, v in motions.items() if v.any()],
        "motion_map_verified": True,
        "has_collisions": collisions,
        "status": "review_with_collisions" if collisions else "review_only",
        "warning": (
            "Triangle contacts detected. Inspect between and self for each mix."
            if collisions
            else "Review only. No triangle contacts detected at the three sampled states."
        ),
        "scope": (
            "BVH triangle pairs between parts and within each part excluding shared vertices. "
            "This test does not detect full containment or validate anatomy."
        ),
    }


def build():
    inputs = {name: checked(name) for name in ("baseline.npz", "candidate.npz", "guide.json")}
    guide = json.loads(Path("guide.json").read_text(encoding="utf-8"))
    if not guide["cards"]:
        raise ValueError("At least one source plane is required")
    for row in guide["cards"]:
        name = row["file"]
        if row.get("accepted", True) is not True:
            raise ValueError("Unregistered plane")
        if not re.fullmatch(r"card[A-Za-z0-9_-]*\.png", name) or name in inputs:
            raise ValueError("Expected unique local card PNGs")
        inputs[name] = checked(name)
    parts = load_parts(guide["parts"])
    motions = {k: np.linalg.norm(b - a, axis=1) for k, (a, b, _) in parts.items()}
    peak = max(float(v.max()) for v in motions.values())
    notes = START + f"\nGlobal peak displacement: {peak:.5f} mm\n\nPart index\n"
    for key, motion in motions.items():
        label = guide["parts"][key]["label"]
        change = f"peak {motion.max():.5f} mm" if motion.any() else "unchanged"
        notes += f"{key} · {label} · {change}\n"
    notes += "\nPacked plane index\n"
    notes += "".join(f"{i:03} · {r['label']}\n" for i, r in enumerate(guide["cards"], 1))
    assemble(guide, parts, motions, peak, notes)
    with tempfile.TemporaryDirectory(dir=Path("temp").resolve()) as work:
        blend = Path(work) / "anatomia.blend"
        report = Path(work) / "reopened.json"
        bpy.ops.wm.save_as_mainfile(filepath=str(blend), compress=True, relative_remap=False)
        info = reopen(blend, guide, parts, motions, peak, inputs, notes)
        report.write_text(json.dumps(info, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        for path in (blend, report):
            os.link(path, path.name)
            with Path(path.name + ".sha256").open("x", encoding="ascii") as side:
                side.write(sha(path) + "\n")
        print(info["warning"], flush=True)


if __name__ == "__main__":
    build()
