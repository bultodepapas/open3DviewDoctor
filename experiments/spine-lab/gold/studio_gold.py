"""Build and reopen the private experimental GOLD scene. Run only through blender.sh."""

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

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "v13"))
from studio13 import (
    add_card,
    anatomy,
    arrays,
    checked,
    compose,
    corners,
    drive,
    image,
    inspect_cards,
    layout,
    seal,
    set_control,
    sha,
    store,
    volume_object,
    world,
)

SCENE = "gold.blend"
REPORT = "gold-reopened.json"
PREVIEW = "gold.png"
VERSIONS = ("GOLD", "V14")
TOLERANCE_MM = 0.0002
START = """GOLD   /   Private experimental review

These surfaces are partial estimates. GOLD is a display experiment.
It does not establish anatomical truth. Do not use it for measurements
or clinical interpretation. Keep the packed images and scene private.

Scene Properties > Custom Properties
Model_view     0   GOLD review     1   V14 baseline
Show_context   0   Spine only      1   Include surrounding structures
MR_card        0   Off             Choose a plane below in Solid > Texture
MR_volume      0   Off             Choose a stack below in Rendered shading

Switch the whole model with Model_view. Use the Outliner eyes to isolate
layers. Unlinked images are in the Image Editor without a 3D position.
The image stacks display windowed signal. Colour and opacity are illustrative.
No scripts need to be enabled.

Object Properties > Custom Properties
Part identifies the original surface. Source tier and state apply to the
source only. Review notes describe the display pass. Both models use LPS.
Flat or open edges may reflect limited coverage.

Registered planes
"""


def group(parent, name):
    layer = bpy.data.collections.new(name)
    parent.children.link(layer)
    return layer


def control(scene, name, maximum, description):
    scene[name] = 0
    scene.id_properties_ui(name).update(min=0, max=maximum, description=description)


def visibility(scene, ob, mode, context):
    for field in ("hide_viewport", "hide_render"):
        drive(scene, ob, field, "Model_view", f"setting != {mode}")
    if context:
        for curve in ob.animation_data.drivers:
            driver = curve.driver
            variable = driver.variables.new()
            variable.name = "surround"
            variable.type = "SINGLE_PROP"
            target = variable.targets[0]
            target.id_type = "SCENE"
            target.id = scene
            target.data_path = '["Show_context"]'
            driver.expression += " or surround == 0"
            if not driver.is_simple_expression:
                raise ValueError("Unexpected context driver")


def surfaces(scene, guide, gold, models, hashes):
    control(scene, "Model_view", 1, "0 GOLD review | 1 Unchanged V14 baseline")
    control(scene, "Show_context", 1, "0 Spine only | 1 Include surrounding structures")
    scene["Source_manifest_SHA256"] = gold["source"]
    scene["Review_SHA256"] = hashes["gold.json"]
    scene["Status"] = "Experimental review only · see START HERE"
    palette = {
        "bone": [0.94, 0.85, 0.72],
        "disc": [0.28, 0.73, 0.73],
        "nervous": [0.98, 0.68, 0.27],
        "muscle": [0.75, 0.39, 0.34],
    }
    for mode, (version, parts) in enumerate(zip(VERSIONS, models, strict=True)):
        root = group(scene.collection, f"0{mode + 1} · {version}")
        spine = group(root, f"{version} · Spine")
        surround = group(root, f"{version} · Context")
        layers = {}
        for key, meta in guide["parts"].items():
            context = key in gold["context"]
            label = meta["layer"] if context else "Discs" if meta["kind"] == "disc" else "Bone"
            category = (context, label)
            if category not in layers:
                layers[category] = group(surround if context else spine, f"{version} · {label}")
            layer = layers[category]
            name = f"{version} · {key}"
            color = palette.get(meta["kind"], meta["color"])
            anatomy(layer, name, dict(meta, color=color), parts[key])
            ob = layer.objects[name]
            ob["Part"] = key
            ob["Version"] = version
            ob["Source_tier"] = meta["tier"]
            ob["Source_state"] = meta["state"]
            ob["Mesh_archive_SHA256"] = hashes["assembly.npz" if mode else "gold.npz"]
            ob["Status"] = "Experimental · baseline" if mode else "Experimental · unchanged"
            ob["Review"] = "Original V14 display surface"
            if not mode:
                if key in gold["changed"]:
                    ob["Status"] = "Experimental · refined"
                ob["Review"] = gold["review"].get(key, "Retained from V14")
            visibility(scene, ob, mode, context)


def references(scene, guide, cards, volumes, gold):
    control(scene, "MR_card", len(guide["cards"]), "Registered plane · see START HERE")
    control(scene, "MR_volume", len(volumes), "Rendered signal stack · see START HERE")
    layer = group(scene.collection, "03 · Registered planes")
    notes = [START]
    for i, row in enumerate(guide["cards"], 1):
        add_card(scene, layer, i, row)
        notes.append(f"{i:03}   {row['label']}")
    for row in cards:
        if not row["accepted"]:
            img = image(row["file"])
            img.use_fake_user = True
            img.name = "Unlinked · " + row["label"]
            img["raw_png"] = row["file"]
    layer = group(scene.collection, "04 · Signal stacks")
    notes.append("\nSignal stacks")
    for i, (key, info) in enumerate(volumes.items(), 1):
        volume_object(scene, layer, i, key, info)
        notes.append(f"{i}   {key}")
    notes.append("\nGOLD review notes")
    notes.extend(f"{key}   {note}" for key, note in gold["review"].items())
    text = bpy.data.texts.new("START HERE")
    text.write("\n".join(notes))
    text.use_fake_user = True
    return text.as_string()


def frame(scene, models, core):
    # Fit the same projection to both variants, excluding the optional context.
    parts = {k: (models[0][k][0], *models[1][k]) for k in core}
    layout(scene, parts)
    points = np.vstack([v for a, b, _ in parts.values() for v in (a, b)]) / 1000
    compose(scene, points, False)
    camera = scene.camera
    rotation = camera.rotation_euler.to_quaternion()
    local = points @ np.asarray(rotation.to_matrix())
    extent = np.ptp(local, axis=0)
    centre = rotation @ Vector((local.min(0) + local.max(0)) / 2)
    scene.render.resolution_x, scene.render.resolution_y = 900, 1400
    camera.data.ortho_scale = float(max(extent[0] * 1400 / 900, extent[1]) * 1.12)
    scene.cycles.volume_step_rate = 0.25
    scene.cycles.samples = 16
    for ob in scene.objects:
        if ob.type in ("LIGHT", "CAMERA"):
            ob.hide_set(True)
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type != "VIEW_3D":
                continue
            space = area.spaces.active
            space.shading.background_color = (0.018, 0.031, 0.046)
            space.lens = 50
            view = space.region_3d
            view.view_location = centre
            view.view_rotation = rotation
            view.view_distance = float(max(extent[0], 1.50 * extent[1]))


def check_images(scene, guide, cards, volumes, hashes):
    error = inspect_cards(scene, guide["cards"], hashes)
    packed = {
        im["raw_png"]: hashlib.sha256(im.packed_file.data).hexdigest()
        for im in bpy.data.images
        if "raw_png" in im
    }
    if packed != {r["file"]: hashes[r["file"]] for r in cards if not r["accepted"]}:
        raise ValueError("Unlinked image mismatch")
    stacks = [ob for ob in scene.objects if "Atlas" in ob]
    if len(stacks) != len(volumes) or any(o.visible_get() or not o.hide_render for o in stacks):
        raise ValueError("Signal stack inventory or initial visibility")
    errors = {}
    for i, (key, info) in enumerate(volumes.items(), 1):
        deps = set_control(scene, "MR_volume", i)
        for ob in stacks:
            active = ob["Atlas"] == key
            if ob.visible_get() != active or ob.hide_render == active:
                raise ValueError("Stack visibility")
        ob = next(ob for ob in stacks if ob["Atlas"] == key)
        tex = next(n for n in ob.data.materials[0].node_tree.nodes if n.type == "TEX_IMAGE")
        if hashlib.sha256(tex.image.packed_file.data).hexdigest() != info["hash"]:
            raise ValueError("Packed stack changed")
        mat = corners(info)
        target = np.asarray([v.co[:] for v in ob.data.vertices]) @ mat[:3, :3].T + mat[:3, 3]
        err = float(np.linalg.norm(world(ob, deps) - 1000 * target, axis=1).max())
        if not np.isfinite(err) or err > TOLERANCE_MM:
            raise ValueError("Stack transform changed")
        errors[key] = err
    set_control(scene, "MR_volume", 0)
    return {
        "planes": len(guide["cards"]),
        "unlinked": len(packed),
        "card_max_mm": error,
        "stack_errors_mm": errors,
    }


def check_models(scene, models, gold):
    inventory = [ob for ob in scene.objects if "Part" in ob]
    errors = {}
    states = {}
    for mode, parts in enumerate(models):
        for context in (0, 1):
            # Inspect the saved default before writing either selector.
            if (mode, context) != (0, 0):
                set_control(scene, "Model_view", mode)
                set_control(scene, "Show_context", context)
            deps = bpy.context.evaluated_depsgraph_get()
            expected = set(parts) if context else set(gold["core"])
            active = set()
            for ob in inventory:
                key = ob["Part"]
                visible = ob["Version"] == VERSIONS[mode] and key in expected
                if ob.visible_get() != visible or ob.hide_render == visible:
                    raise ValueError("Model visibility mismatch")
                if not visible:
                    continue
                if key in active:
                    raise ValueError("Overlaid versions")
                active.add(key)
                v, f = parts[key]
                actual = world(ob, deps)
                mesh = ob.evaluated_get(deps).data
                if (len(mesh.polygons), len(mesh.loops), actual.shape) != (len(f), f.size, v.shape):
                    raise ValueError("Mesh dimensions changed")
                faces = np.empty(f.shape, "i")
                mesh.loops.foreach_get("vertex_index", faces.ravel())
                err = float(np.linalg.norm(actual - v, axis=1).max())
                if not np.isfinite(err) or err > TOLERANCE_MM or not np.array_equal(faces, f):
                    raise ValueError("Patient frame or topology changed")
                errors[ob.name] = max(err, errors.get(ob.name, 0))
            if expected != active:
                raise ValueError("Unexpected set of visible surfaces")
            states[f"{mode}-{context}"] = len(active)
    if len(errors) != len(inventory) or len(inventory) != sum(map(len, models)):
        raise ValueError("Incomplete verification")
    return {"errors_mm": errors, "visibility": {"passed": True, "states": states}}


def inputs():
    documents = ("guide.json", "cards.json", "volumes.json", "gold.json")
    hashes = {name: checked(name) for name in (*documents, "assembly.npz", "gold.npz")}
    guide, cards, volumes, gold = [json.loads(Path(name).read_bytes()) for name in documents]
    if guide["assembly"] != hashes["assembly.npz"] or not re.fullmatch(
        "[a-f0-9]{64}", gold["source"]
    ):
        raise ValueError("Source mismatch")
    if guide["cards"] != [c for c in cards if c["accepted"]]:
        raise ValueError("Registration mismatch")
    for row in [*cards, *volumes.values()]:
        name = row["file"]
        if Path(name).name != name or Path(name).suffix.lower() != ".png":
            raise ValueError("Expected a staged PNG")
        hashes[name] = checked(name)
    models = arrays("gold.npz"), arrays("assembly.npz")
    keys = guide["parts"].keys()
    if not gold["core"] or any(m.keys() != keys for m in models):
        raise ValueError("Unexpected part inventory")
    groups = gold["core"] + gold["context"]
    if len(groups) != len(keys) or set(groups) != keys:
        raise ValueError("Invalid core and context partition")
    changed = {
        key
        for key in keys
        if any(
            not np.array_equal(a, b) for a, b in zip(models[0][key], models[1][key], strict=True)
        )
    }
    if changed != set(gold["changed"]) or not changed <= gold["review"].keys() <= keys:
        raise ValueError("Display edits and review disagree")
    return hashes, guide, cards, volumes, gold, models


def open_default(path):
    bpy.ops.wm.open_mainfile(filepath=str(path.resolve()), load_ui=True, use_scripts=False)
    scene = bpy.context.scene
    if (
        any(scene[k] != 0 for k in ("Model_view", "Show_context", "MR_card", "MR_volume"))
        or scene.unit_settings.system != "METRIC"
        or scene.unit_settings.scale_length != 1
    ):
        raise ValueError("Unexpected initial scene")
    return scene


def build():
    hashes, guide, cards, volumes, gold, models = inputs()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.name = "GOLD · Experimental spine review"
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.length_unit = "MILLIMETERS"
    surfaces(scene, guide, gold, models, hashes)
    notes = references(scene, guide, cards, volumes, gold)
    frame(scene, models, gold["core"])
    scene.update_tag()
    bpy.context.view_layer.update()
    with tempfile.TemporaryDirectory(dir=os.environ["TMPDIR"]) as tmp:
        path = Path(tmp) / SCENE
        bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True, relative_remap=False)
        scene = open_default(path)
        if (
            bpy.data.texts["START HERE"].as_string() != notes
            or scene["Source_manifest_SHA256"] != gold["source"]
        ):
            raise ValueError("Review notes or source changed")
        report = check_models(scene, models, gold)
        report.update(check_images(scene, guide, cards, volumes, hashes))
        if any(checked(k) != v for k, v in hashes.items()):
            raise ValueError("Changed input")
        report.update(
            hash=sha(path), inputs=hashes, parts=len(guide["parts"]), source=gold["source"]
        )
        os.link(path, SCENE)
        seal(SCENE)
        store(REPORT, report)


def render():
    from render import check_png

    checked(REPORT)
    report = json.loads(Path(REPORT).read_bytes())
    if checked(SCENE) != report["hash"] or report["visibility"]["passed"] is not True:
        raise ValueError("Unverified scene")
    scene = open_default(Path(SCENE))
    with tempfile.TemporaryDirectory(dir=os.environ["TMPDIR"]) as tmp:
        path = Path(tmp) / PREVIEW
        scene.render.filepath = str(path)
        if bpy.ops.render.render(write_still=True) != {"FINISHED"}:
            raise ValueError("Render failed")
        check_png(path, (scene.render.resolution_x, scene.render.resolution_y))
        os.link(path, PREVIEW)
        seal(PREVIEW)


if __name__ == "__main__":
    {"build": build, "render": render}[sys.argv[1]]()
