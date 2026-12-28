"""Offline review of two indexed surfaces and packed image planes. Run with blender.sh."""

import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

# Reuse the lab's fixed geometry checks. No previous run or Blender file is loaded.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "v6"))
from validate_scene import check_grid, geometry, sha, world

TOLERANCE_MM = 0.0002
START = """V10   /   PRIVATE TRANSFER REVIEW

Scene Properties > Custom Properties
V10_mix    0 = original Basis, 1 = candidate. Intermediate shapes are interpolations.
MR_card    0 = hide images. Choose an image number below to show a packed plane.
Use the Outliner eyes to hide a layer or an individual part.
Use Solid shading with Texture colour. Planes are excluded from renders.
Coordinates follow LPS. One Blender unit is one metre. Dimensions display in mm.

Review only. Check reopened.json for intersections before using this scene.
Overlapping parts are retained for inspection. Triangle contacts do not establish
anatomical contact. Only the endpoints and midpoint have been checked.
Neither geometry nor registration has been validated against anatomical truth.
Images are display derivatives. Colours identify parts and do not encode tissue properties.
Keep the project and its packed images private. Use a copy for edits.

"""


def checked(name):
    for path in (Path(name), Path(name + ".sha256")):
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"Missing or unsafe file: {path}")
    digest = sha(name)
    if digest != Path(name + ".sha256").read_text(encoding="ascii").strip():
        raise ValueError(f"Digest mismatch: {name}")
    return digest


def load_parts(keys):
    with (
        np.load("baseline.npz", allow_pickle=False) as original,
        np.load("candidate.npz", allow_pickle=False) as trial,
    ):
        expected = {k + suffix for k in keys for suffix in ("__v", "__f")}
        for source in (original, trial):
            if not keys or set(source.files) != expected or len(source.files) != len(expected):
                raise ValueError("Incomplete or unexpected parts")
        parts = {}
        for key in keys:
            a, b = original[key + "__v"], trial[key + "__v"]
            faces, other = original[key + "__f"], trial[key + "__f"]
            if (
                a.ndim != 2
                or a.shape[1] != 3
                or a.shape != b.shape
                or not len(a)
                or any(x.dtype.kind not in "iuf" or not np.isfinite(x).all() for x in (a, b))
                or faces.ndim != 2
                or faces.shape[1] != 3
                or not len(faces)
                or any(x.dtype.kind not in "iu" for x in (faces, other))
                or not np.array_equal(faces, other)
                or faces.min() < 0
                or faces.max() >= len(a)
            ):
                raise ValueError(f"Incompatible vertices or triangles: {key}")
            parts[key] = (a.astype(float), b.astype(float), faces.astype(np.int32))
        return parts


def drive(scene, target, field, prop, expression):
    curve = target.driver_add(field)
    driver = curve.driver
    driver.type = "SCRIPTED"
    var = driver.variables.new()
    var.name = "setting"
    var.type = "SINGLE_PROP"
    ref = var.targets[0]
    ref.id_type = "SCENE"
    ref.id = scene
    ref.data_path = f'["{prop}"]'
    driver.expression = expression
    if not driver.is_simple_expression:
        raise ValueError("Unexpected driver")
    # Use an identity mapping. Blender's default Bezier handles can round
    # the exact 0.5 setting slightly down even on a straight line.
    if prop == "V10_mix":
        for point in curve.keyframe_points:
            point.interpolation = "LINEAR"
        curve.update()


def material(name):
    mat = bpy.data.materials.new(name)
    if bpy.app.version < (5, 0, 0):
        mat.use_nodes = True
    return mat


def add_part(scene, layer, key, item, part):
    a, b, faces = part
    color = np.asarray(item["color"], float)
    if color.shape != (3,) or not np.all((color >= 0) & (color <= 1)):
        raise ValueError("Expected RGB in [0,1]")
    rgb = np.where(color <= 0.04045, color / 12.92, ((color + 0.055) / 1.055) ** 2.4)
    mat = material(key)
    mat.diffuse_color = (*rgb, 1)
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (*rgb, 1)
    bsdf.inputs["Roughness"].default_value = 0.58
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
    ob["Maximum indexed motion (mm)"] = float(np.linalg.norm(b - a, axis=1).max())
    ob.shape_key_add(name="Basis", from_mix=False)
    candidate = ob.shape_key_add(name="V10 candidate", from_mix=False)
    candidate.data.foreach_set("co", np.ascontiguousarray(b / 1000, dtype="f").ravel())
    candidate.value = scene["V10_mix"]
    drive(scene, candidate, "value", "V10_mix", "setting")


def add_card(scene, layer, i, row):
    name = f"{i:03} · {row['label']}"
    mat = np.asarray(row["matrix"], float)
    if (
        mat.shape != (4, 4)
        or not np.isfinite(mat).all()
        or not np.allclose(mat[3], [0, 0, 0, 1])
        or np.linalg.matrix_rank(mat[:3, :2]) != 2
    ):
        raise ValueError("Invalid plane transform")
    image = bpy.data.images.load(str(Path(row["file"]).resolve()), check_existing=False)
    if list(image.size) != row["size"] or image.file_format != "PNG":
        raise ValueError("Unexpected image format or size")
    image.pack()
    image.filepath = "//" + row["file"]
    # The supplied affine maps pixel centres. The four edges lie half a sample beyond them.
    w, h = row["size"]
    xy = np.array([[0, 0], [w, 0], [w, h], [0, h]], float) - 0.5
    corners = xy @ mat[:3, :2].T + mat[:3, 3]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata((corners / 1000).tolist(), [], [(0, 3, 2, 1)])
    uv = mesh.uv_layers.new()
    for loop in mesh.loops:
        uv.data[loop.index].uv = ((0, 1), (1, 1), (1, 0), (0, 0))[loop.vertex_index]
    surface = material(name)
    nodes = surface.node_tree.nodes
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    emit = nodes.new("ShaderNodeEmission")
    tex = nodes.new("ShaderNodeTexImage")
    tex.image = image
    tex.interpolation = "Closest"
    surface.node_tree.links.new(tex.outputs["Color"], emit.inputs["Color"])
    surface.node_tree.links.new(emit.outputs[0], out.inputs["Surface"])
    nodes.active = tex
    mesh.materials.append(surface)
    mesh.update()
    ob = bpy.data.objects.new(name, mesh)
    layer.objects.link(ob)
    ob["MR_index"] = i
    ob.hide_select = ob.hide_render = True
    drive(scene, ob, "hide_viewport", "MR_card", f"setting != {i}")


def layout(scene, parts):
    scene.view_settings.view_transform = "Standard"
    rotation = Vector((-0.78, 0.56, -0.18)).to_track_quat("-Z", "Y")
    bounds = np.array([v.min(0) for a, b, _ in parts.values() for v in (a, b)])
    low = bounds.min(0) / 1000
    high = np.max([v.max(0) for a, b, _ in parts.values() for v in (a, b)], axis=0) / 1000
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type != "VIEW_3D":
                continue
            space = area.spaces.active
            space.overlay.show_overlays = False
            space.clip_start = 0.0001
            space.shading.type = "SOLID"
            space.shading.color_type = "TEXTURE"
            space.shading.show_cavity = True
            space.shading.cavity_type = "WORLD"
            space.shading.background_type = "VIEWPORT"
            space.shading.background_color = (0.028, 0.04, 0.056)
            view = space.region_3d
            view.view_rotation = rotation
            view.view_perspective = "ORTHO"
            view.view_distance = max(float(np.linalg.norm(high - low)) * 1.24, 0.002)
            view.view_location = Vector((low + high) / 2)


def assemble(guide, parts, notes):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.name = "V10 · Review only · Check overlaps"
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0
    scene.unit_settings.length_unit = "MILLIMETERS"
    scene["V10_mix"] = 1.0
    scene.id_properties_ui("V10_mix").update(min=0.0, max=1.0, description="0 Basis, 1 candidate")
    scene["MR_card"] = 0
    scene.id_properties_ui("MR_card").update(
        min=0, max=len(guide["cards"]), description="0 hides the packed planes"
    )
    layers = {}
    for key, item in guide["parts"].items():
        title = "Other parts"
        if key.startswith("vertebrae_"):
            title = "Vertebrae"
        elif key.startswith("intervertebral_disc_"):
            title = "Discs"
        if title not in layers:
            layers[title] = bpy.data.collections.new(title)
            scene.collection.children.link(layers[title])
        add_part(scene, layers[title], key, item, parts[key])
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


def set_control(scene, name, value):
    scene[name] = value
    scene.update_tag()
    bpy.context.view_layer.update()
    return bpy.context.evaluated_depsgraph_get()


def inspect_cards(scene, rows, inputs):
    cards = [ob for ob in scene.objects if "MR_index" in ob]
    if sorted(ob["MR_index"] for ob in cards) != list(range(1, len(rows) + 1)):
        raise ValueError("Unexpected card collection")
    if any(ob.visible_get() for ob in cards):
        raise ValueError("Expected all cards hidden at startup")
    errors = []
    for ob in cards:
        i = ob["MR_index"]
        row = rows[i - 1]
        deps = set_control(scene, "MR_card", i)
        if [c["MR_index"] for c in cards if c.visible_get()] != [i]:
            raise ValueError("Card visibility mismatch")
        error, _ = check_grid(ob, row, deps)
        packed = ob.data.materials[0].node_tree.nodes.active.image.packed_file
        if hashlib.sha256(packed.data).hexdigest() != inputs[row["file"]]:
            raise ValueError("Packed image changed")
        errors.append(error)
    set_control(scene, "MR_card", 0)
    maximum = max(errors, default=0.0)
    if not np.isfinite(maximum) or maximum > TOLERANCE_MM:
        raise ValueError("Pixel centres changed")
    return maximum


def inspect_mix(scene, parts, value):
    deps = set_control(scene, "V10_mix", value)
    evaluated = {}
    errors = {}
    for ob in scene.objects:
        if "Part" not in ob:
            continue
        key = ob["Part"]
        a, b, faces = parts[key]
        # The original datablock stores the saved value. The dependency graph owns
        # the live driver result, just as it owns the deformed vertex coordinates.
        keys = ob.data.shape_keys.evaluated_get(deps).key_blocks
        if list(keys.keys()) != ["Basis", "V10 candidate"] or keys[1].value != value:
            raise ValueError(f"Invalid evaluated shape key at mix {value}: {keys[1].value}")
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


def reopen(path, guide, parts, inputs, notes):
    digest = sha(path)
    bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=True, use_scripts=False)
    scene = bpy.context.scene
    rows = guide["cards"]
    if (
        scene["V10_mix"] != 1.0
        or scene["MR_card"] != 0
        or scene.unit_settings.system != "METRIC"
        or scene.unit_settings.scale_length != 1
        or scene.unit_settings.length_unit != "MILLIMETERS"
        or len(scene.objects) != len(parts) + len(rows)
        or bpy.data.texts["START HERE"].as_string() != notes
    ):
        raise ValueError("Unexpected scene defaults")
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
        "has_collisions": collisions,
        "status": "review_with_collisions" if collisions else "review_only",
        "warning": (
            "Triangle contacts detected. Retained for review only. Inspect between and self for each mix."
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
    for row in guide["cards"]:
        name = row["file"]
        if not re.fullmatch(r"card[A-Za-z0-9_-]*\.png", name):
            raise ValueError("Expected a local card PNG")
        inputs[name] = checked(name)
    parts = load_parts(guide["parts"])
    notes = START + "".join(f"{i:03} · {r['label']}\n" for i, r in enumerate(guide["cards"], 1))
    assemble(guide, parts, notes)
    with tempfile.TemporaryDirectory(dir=Path("temp").resolve()) as work:
        blend = Path(work) / "anatomia.blend"
        report = Path(work) / "reopened.json"
        bpy.ops.wm.save_as_mainfile(filepath=str(blend), compress=True, relative_remap=False)
        info = reopen(blend, guide, parts, inputs, notes)
        report.write_text(json.dumps(info, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        for path in (blend, report):
            os.link(path, path.name)
            with Path(path.name + ".sha256").open("x", encoding="ascii") as side:
                side.write(sha(path) + "\n")
        print(info["warning"], flush=True)


if __name__ == "__main__":
    build()
