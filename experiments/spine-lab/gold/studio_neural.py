"""Optional GOLD 02 review controls. Imported inside the offline Blender builder."""

import json
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector
from studio12 import material
from studio13 import checked, drive, set_control, world

VERSIONS = ("GOLD 02", "GOLD 01")
CORD = "spinal_cord"
CANAL = "spinal_canal"
START = """GOLD 02   /   Private experimental review

Keep this file and all packed images private. These partial surface estimates
are for visual comparison only. Coverage can end abruptly. Do not use the
scene for measurements or clinical interpretation. Leave scripts disabled.

SCENE PROPERTIES   /   Custom Properties
Model_view       0   GOLD 02                  1   GOLD 01
Show_context     0   Spine only               1   Include surrounding layers
Neural_view      0   Use Show_context
                 1   Cord and canal only
                 2   Cord and axial review outlines only
MR_card          0   Off     Choose a registered plane in Solid > Texture
MR_volume        0   Off     Choose a signal stack in Rendered shading

REVIEW   /   Use Model_view to switch editions in any of the three views.
The cord is amber. Switch to Rendered shading for the translucent blue canal
or enable Overlays in Solid to inspect its wireframe. Hide individual layers
with the Outliner eyes.

With Neural_view 2, leave MR_card at 0 to see all available cyan outlines.
Set it to an indexed card to see just that plane's outlines over its image.
Use the Outliner to hide the cord for an unobstructed view of the plane.
Cards appear in the viewport only. Reset both MR controls to 0 for surfaces.

Cyan outlines flag ambiguous repeated low signal on registered axial images.
They are shared review marks for both editions. They do not identify nerves,
establish anatomy or imply continuity between slices. Stroke width is purely
illustrative. A plane without marks carries no interpretation.

PROVENANCE   /   Object Properties > Custom Properties
Part and Version identify each surface. Source tier and state describe only
the source. Review describes the display pass. Both models and the outlines
share the original LPS frame. Colours and stack opacity are display choices.
Unlinked images are available in the Image Editor without a 3D position.
"""


def plane_error(points, row):
    """The staged affine maps pixel centres to LPS mm, including oblique planes."""
    affine = np.asarray(row["matrix"], float)
    axes = affine[:3, :2]
    delta = points - affine[:3, 3]
    xy, _, rank, _ = np.linalg.lstsq(axes, delta.T, rcond=None)
    if rank != 2 or np.any(xy.T < -0.5) or np.any(xy.T > np.asarray(row["size"]) - 0.5):
        raise ValueError("Outline outside registered image")
    return float(np.linalg.norm(delta - xy.T @ axes.T, axis=1).max())


def load(gold, hashes, cards, tolerance):
    if (
        not gold["core"]
        or set(gold["context"]).intersection(gold["core"])
        or not {CORD, CANAL} <= set(gold["context"])
    ):
        raise ValueError("Unexpected GOLD 02 inventory")
    for name, key in (("prior.npz", "prior"), ("marks.json", "marks")):
        hashes[name] = checked(name)
        if hashes[name] != gold[key]:
            raise ValueError("GOLD 02 input mismatch")
    items = json.loads(Path("marks.json").read_bytes())["items"]
    if not isinstance(items, list):
        raise TypeError("Expected a list of axial outlines")
    grouped = {}
    for item in items:
        index = item["card"]
        p = np.asarray(item["xyz"], float)
        if (
            type(index) is not int
            or not 1 <= index <= len(cards)
            or p.ndim != 2
            or p.shape[1] != 3
            or len(p) < 3
            or not np.isfinite(p).all()
            or len(np.unique(p, axis=0)) != len(p)
            or plane_error(p, cards[index - 1]) > tolerance
        ):
            raise ValueError("Invalid axial review outline")
        grouped.setdefault(index, []).append(p)
    return grouped


def add_gate(scene, ob, prop, variable, suffix):
    """Extend both visibility drivers with a second scene control."""
    for curve in ob.animation_data.drivers:
        driver = curve.driver
        var = driver.variables.new()
        var.name = variable
        var.type = "SINGLE_PROP"
        target = var.targets[0]
        target.id_type = "SCENE"
        target.id = scene
        target.data_path = f'["{prop}"]'
        driver.expression += suffix
        if not driver.is_simple_expression:
            raise ValueError("Unexpected visibility driver")


def surface(scene, ob, context):
    key = ob["Part"]
    if key == CANAL:
        ob.display_type = "WIRE"
        shader = ob.data.materials[0].node_tree.nodes["Principled BSDF"]
        shader.inputs["Alpha"].default_value = 0.18
    suffix = {CORD: "", CANAL: " or focus == 2"}.get(key, " or focus != 0")
    add_gate(scene, ob, "Neural_view", "focus", suffix)
    if context:
        add_gate(scene, ob, "Show_context", "surround", " or (surround == 0 and focus == 0)")


def outlines(scene, layer, marks, digest):
    if not marks:
        return
    ink = material("Axial review · ambiguous signal")
    ink.diffuse_color = (0.06, 0.88, 1.0, 1.0)
    shader = ink.node_tree.nodes["Principled BSDF"]
    shader.inputs["Base Color"].default_value = ink.diffuse_color
    shader.inputs["Emission Color"].default_value = ink.diffuse_color
    shader.inputs["Emission Strength"].default_value = 0.85
    for index, lines in sorted(marks.items()):
        name = f"{index:03} · Axial review"
        data = bpy.data.curves.new(name, "CURVE")
        data.dimensions = "3D"
        data.bevel_depth = 0.00015
        data.bevel_resolution = 2
        data.materials.append(ink)
        # One independent cyclic polyline per outline. No spline spans two planes.
        for points in lines:
            spline = data.splines.new("POLY")
            spline.points.add(len(points) - 1)
            co = np.column_stack((points / 1000, np.ones(len(points))))
            spline.points.foreach_set("co", co.astype("f").ravel())
            spline.use_cyclic_u = True
        ob = bpy.data.objects.new(name, data)
        layer.objects.link(ob)
        ob["Review_card"] = index
        ob["Marks_SHA256"] = digest
        ob["Status"] = "Ambiguous image signal only · no anatomical identification"
        ob.show_in_front = True
        for field in ("hide_viewport", "hide_render"):
            drive(scene, ob, field, "Neural_view", "setting != 2")
        add_gate(scene, ob, "MR_card", "plane", f" or (plane != 0 and plane != {index})")


def check(scene, cards, marks, digest, tolerance):
    objects = [o for o in scene.objects if "Review_card" in o]
    surfaces = [o for o in scene.objects if "Part" in o]
    if scene["Neural_view"] != 0 or sorted(ob["Review_card"] for ob in objects) != sorted(marks):
        raise ValueError("Unexpected axial review inventory")

    def check_outlines(enabled, card=0):
        for ob in objects:
            visible = enabled and card in (0, ob["Review_card"])
            if ob.visible_get() != visible or ob.hide_render == visible:
                raise ValueError("Axial review visibility mismatch")

    check_outlines(False)
    states = {}
    for focus, expected in ((1, {CORD, CANAL}), (2, {CORD})):
        set_control(scene, "Neural_view", focus)
        for mode, version in enumerate(VERSIONS):
            set_control(scene, "Model_view", mode)
            for context in (0, 1):
                set_control(scene, "Show_context", context)
                check_outlines(focus == 2)
                for ob in surfaces:
                    visible = ob["Version"] == version and ob["Part"] in expected
                    if ob.visible_get() != visible or ob.hide_render == visible:
                        raise ValueError("Isolated surface visibility mismatch")
                states[f"{focus}-{mode}-{context}"] = len(expected)

    maximum = plane_max = 0.0
    count = points = 0
    for ob in objects:
        index = ob["Review_card"]
        deps = set_control(scene, "MR_card", index)
        check_outlines(True, index)
        ev = ob.evaluated_get(deps)
        if ev.type != "CURVE" or ob["Marks_SHA256"] != digest:
            raise ValueError("Changed review layer")
        matrix = np.asarray(ev.matrix_world)
        for spline, target in zip(ev.data.splines, marks[index], strict=True):
            if (
                spline.type != "POLY"
                or not spline.use_cyclic_u
                or len(spline.points) != len(target)
            ):
                raise ValueError("Changed outline topology")
            coords = np.asarray([p.co[:3] for p in spline.points])
            actual = 1000 * (coords @ matrix[:3, :3].T + matrix[:3, 3])
            error = float(np.linalg.norm(actual - target, axis=1).max())
            plane = plane_error(actual, cards[index - 1])
            if not np.isfinite([error, plane]).all() or max(error, plane) > tolerance:
                raise ValueError("Changed outline position")
            maximum = max(error, maximum)
            plane_max = max(plane, plane_max)
            count += 1
            points += len(target)
    for name in ("MR_card", "Neural_view", "Model_view", "Show_context"):
        set_control(scene, name, 0)
    check_outlines(False)
    return {
        "passed": True,
        "states": states,
        "marks": count,
        "cards": len(marks),
        "points": points,
        "max_mm": maximum,
        "plane_max_mm": plane_max,
    }


def portrait(scene, report):
    """Reframe the unsaved render session for the isolated cord and review layer."""
    if report.get("neural", {}).get("passed") is not True:
        raise ValueError("Unverified isolated views")
    deps = set_control(scene, "Neural_view", 1)
    # The thumbnail combines the translucent canal with the isolated outlines
    # for spatial context. The saved scene keeps those modes separate.
    for ob in scene.objects:
        if "Review_card" in ob:
            ob.driver_remove("hide_render")
            ob.driver_remove("hide_viewport")
            ob.hide_render = False
            ob.hide_viewport = False
    bpy.context.view_layer.update()
    visible = [ob for ob in scene.objects if not ob.hide_render]
    points = [world(ob, deps) / 1000 for ob in visible if "Part" in ob]
    for ob in visible:
        if "Review_card" in ob:
            points.append(np.array([ob.matrix_world @ Vector(v) for v in ob.bound_box]))
    camera = scene.camera
    axis = Vector((0.8, -1.0, 0.54)).normalized()
    rotation = (-axis).to_track_quat("-Z", "Y")
    local = np.vstack(points) @ np.asarray(rotation.to_matrix())
    centre = rotation @ Vector((local.min(0) + local.max(0)) / 2)
    extent = np.ptp(local, axis=0)
    scene.render.resolution_x, scene.render.resolution_y = 720, 1600
    camera.data.ortho_scale = float(max(extent[0] * 1600 / 720, extent[1]) * 1.16)
    camera.location = centre + axis * 0.8
    camera.rotation_euler = rotation.to_euler()
    scene.cycles.samples = 32
