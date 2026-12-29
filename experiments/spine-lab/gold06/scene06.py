"""Headless assembly of the private comparison and independent post-save readback."""

import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "gold05"))
import scene05 as previous

# isort: split
from scene04 import (
    add_gate,
    build,
    checked,
    drive,
    material,
    plate,
    read,
    set_control,
    studio,
    write_render,
)

VERSIONS = ("GOLD 06", "GOLD 05")
NOTES = """GOLD 06   /   IMAGE SUPPORT   /   Experimental, private

Every surface is a model. No colour identifies tissue or establishes accuracy.
Teal = local contrast on two or more orientations. Sand = one orientation.
Lilac = weak signal change or unsuitable sampling direction.
Grey = no slice at the face centre. Slate blue = approximate crop limit.
Coral = competing masks, mismatch with mesh or unstable alignment.
Orange = local hypothesis, inferred context, proxy or unassigned signal.
Markers locate disagreement, including possible omissions in empty space.
Review_point 0 hides them. Positive numbers select a single crosshair in 3D.
Use the matching marker number in the companion viewer to see the native slices.
Absence of a marker is not confirmation of anatomy.
Model_view 0 shows the audit. 1 shows the previous GOLD 05 presentation.
Section_view 2 shows the prior sacrum in place of the current bone layer.
Treat any residual space in the posterior estimate as unresolved.
Face attributes contain independent coverage, edge and proposal flags.
Do not infer a physical gap from a drawn boundary.
SlabBits, SampleBits and EdgeBits use 1 sagittal, 2 coronal and 4 axial.
MaskConflict 1 flags disagreement between masks. 2 flags both against mesh.
The audit samples one face centre, not the area of every point in a triangle.
Do not enable automatic scripts or use this illustration to diagnose.
"""


def rgb(hexadecimal):
    rgb = np.array(list(bytes.fromhex(hexadecimal))) / 255.0
    return (*np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4), 1.0)


def palette(rows):
    result = []
    for title, color in rows:
        mat = material("Audit / " + title)
        mat.diffuse_color = rgb(color)
        bs = mat.node_tree.nodes["Principled BSDF"]
        bs.inputs["Base Color"].default_value = mat.diffuse_color
        bs.inputs["Roughness"].default_value = 0.78
        result.append(mat)
    return result


def add_points(scene, markers):
    studio.control(
        scene,
        "Review_point",
        len(markers),
        "0 Hidden | 1 onwards: model discrepancy index in START HERE",
    )
    group = studio.group(scene.collection, "11 · Discrepancy markers / no anatomy")
    mat = material("Review cursor")
    mat.diffuse_color = (1.0, 0.06, 0.16, 1.0)
    for row in markers:
        i = row["index"]
        centre = np.asarray(row["at"]) * 0.001
        data = bpy.data.curves.new("Locator", "CURVE")
        data.dimensions = "3D"
        data.bevel_depth = 0.00019
        data.materials.append(mat)
        for axis in np.eye(3):
            line = data.splines.new("POLY")
            line.points.add(1)
            for p, d in zip(line.points, [-1.0, 1.0], strict=True):
                p.co = (*(centre + d * 0.003 * axis), 1.0)
        obj = bpy.data.objects.new(f"Review {i:03} / " + row["key"], data)
        group.objects.link(obj)
        obj["Locator"] = i
        obj["Meaning"] = row["kind"] + " discrepancy, not anatomy"
        obj.show_in_front = True
        obj.visible_shadow = False
        for prop in ("hide_render", "hide_viewport"):
            drive(scene, obj, prop, "Review_point", f"setting != {i}")
        add_gate(scene, obj, "MR_card", "card", " or card != 0")
        add_gate(scene, obj, "Model_view", "old", " or old != 0")


ATTR = ("SlabBits", "SampleBits", "EdgeBits", "MaskConflict", "Proposal", "Crop", "DisplayCode")


def decorate(scene, inputs):
    # Reuse the original comparison controls, with GOLD 05 now in the parent slot.
    audit = read("audit.json")
    rep = read("report.json")
    markers = read("markers.json")["markers"]
    if (
        checked("map.npz") != rep["map"]
        or rep["geometry"] != checked("gold.npz")
        or rep["planes"] != checked("planes.json")
    ):
        raise ValueError("Unbound audit")
    mats = palette(audit["palette"])
    scene["Status"] = "Experimental coverage and contrast audit. Compare with native images."
    scene["Audit_SHA256"] = checked("report.json")
    scene.id_properties_ui("Section_view").update(
        description="0 Clean | 1 Current | 2 Prior sacrum instead of current bones"
    )
    with np.load("map.npz", allow_pickle=False) as flags:
        for ob in scene.objects:
            if ob.get("Group") == "Bone":
                add_gate(scene, ob, "Section_view", "previous", " or previous == 2")
            if ob.type == "FONT" and ob.name.startswith("Assembly scope"):
                ob.data.body = "GOLD 06   /   MODEL REVIEW   /   NO CLINICAL VALIDATION\nTeal = repeated edge   Coral = review   Orange = inferred"
            if ob.get("Version") == VERSIONS[1] and ob.get("Part") == "sacrum":
                mesh = ob.data
                ids = np.empty(len(mesh.polygons), "i")
                mesh.polygons.foreach_get("material_index", ids)
                mesh.materials.append(mats[5])
                ids[(ids == 0) & (flags["sacrum"][:, 4] > 0)] = len(mesh.materials) - 1
                mesh.polygons.foreach_set("material_index", ids)
                mesh.update()
            key = ob.get("Part") if ob.get("Version") == VERSIONS[0] else ob.get("Signal")
            if not key:
                continue
            values = flags[key]
            mesh = ob.data
            if len(values) != len(mesh.polygons):
                raise ValueError("Wrong face count")
            mesh.materials.clear()
            for mat in mats:
                mesh.materials.append(mat)
            mesh.polygons.foreach_set("material_index", values[:, -1].astype("i"))
            for j, name in enumerate(ATTR):
                attribute = mesh.attributes.new(name, "INT", "FACE")
                attribute.data.foreach_set("value", values[:, j].astype("i"))
            mesh.update()
            ob["Audit"] = "Local contrast and coverage only. Read START HERE."
            ob["Registration_review"] = rep["results"][key]["pose_warning"]
    add_points(scene, markers)
    text = bpy.data.texts["START HERE"]
    listing = "\n\nREVIEW POINTS / NO ANATOMICAL CLAIM\n" + "\n".join(
        f"{r['index']:03}   {r['key']}   {r['kind']}" for r in markers
    )
    text.from_string(text.as_string() + listing)
    focus = Vector(np.asarray(read("inputs.json")["focus"]) * 0.001)
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                view = area.spaces.active.region_3d
                view.view_perspective = "ORTHO"
                view.view_rotation = Vector((0, -1, 0)).to_track_quat("-Z", "Y")
                view.view_location = focus + Vector((-0.011, 0, 0.006))
                view.view_distance = 0.15


def verify(scene):
    result = previous.check_swap(scene)
    if scene["Audit_SHA256"] != checked("report.json"):
        raise ValueError("Wrong audit")
    seen = set()
    with np.load("map.npz", allow_pickle=False) as flags:
        for ob in scene.objects:
            key = ob.get("Part") if ob.get("Version") == VERSIONS[0] else ob.get("Signal")
            if not key:
                continue
            values = flags[key]
            data = np.empty(len(values), "i")
            ob.data.polygons.foreach_get("material_index", data)
            if not np.array_equal(data, values[:, -1]):
                raise ValueError("Colour map changed")
            for j, name in enumerate(ATTR):
                ob.data.attributes[name].data.foreach_get("value", data)
                if not np.array_equal(data, values[:, j]):
                    raise ValueError("Audit attributes changed")
            seen.add(key)
        if set(flags.files) != seen:
            raise ValueError("Lost surface audit")
    markers = read("markers.json")["markers"]
    set_control(scene, "MR_card", 0)
    loc = [ob for ob in scene.objects if "Locator" in ob]
    if len(markers) != len(loc):
        raise ValueError("Lost markers")
    for r in markers:
        set_control(scene, "Review_point", r["index"])
        visible = [ob for ob in loc if ob.visible_get() or not ob.hide_render]
        if len(visible) != 1 or visible[0]["Locator"] != r["index"]:
            raise ValueError("Wrong marker")
        pts = visible[0].data.splines[0].points
        if not np.allclose(np.mean([p.co[:3] for p in pts], 0) * 1000, r["at"], atol=0.0001):
            raise ValueError("Marker moved")
    set_control(scene, "MR_card", 1)
    if any(o.visible_get() or not o.hide_render for o in loc):
        raise ValueError("Marker on native card")
    return dict(result, maps=len(seen), markers=len(loc), audit=scene["Audit_SHA256"])


def render(mode):
    report = read("checked.json")
    if not report["verified"] or report["hash"] != checked("gold06.blend"):
        raise ValueError("Unverified scene")
    scene = studio.open_default(Path("gold06.blend"))
    cfg = read("inputs.json")
    if mode == "section":
        cards = read("guide.json")["cards"]
        i, c = next(
            (i, c)
            for i, c in enumerate(cards, 1)
            if c["series"] == "cross" and c["slice"] == cfg["request"]["slice"]
        )
        set_control(scene, "Section_view", 1)
        plate.zoom(scene, c, i, cfg["request"]["pixel"])
    elif mode in ("previous", "posterior", "spine"):
        set_control(scene, "Model_view", int(mode == "previous"))
        cam = scene.camera
        for constraint in cam.constraints:
            constraint.driver_remove("influence")
        cam.constraints.clear()
        cam.data.driver_remove("ortho_scale")
        cam.data.ortho_scale = 0.108
        cam.location = Vector(np.asarray(cfg["focus"]) * 0.001) + Vector((-0.012, 0.8, 0.003))
        cam.rotation_euler = Vector((0, -1, 0)).to_track_quat("-Z", "Y").to_euler()
        scene.render.resolution_x = 1080
        scene.render.resolution_y = 900
        if mode == "spine":
            v = np.vstack(
                [
                    np.array(o.bound_box)
                    for o in scene.objects
                    if o.get("Version") == VERSIONS[0] and not o.hide_render
                ]
            )
            axis = Vector((0.68, 1, 0.05)).normalized()
            cam.location = Vector((v.max(0) + v.min(0)) * 0.5) + 0.8 * axis
            cam.rotation_euler = (-axis).to_track_quat("-Z", "Y").to_euler()
            cam.data.ortho_scale = float(np.ptp(v[:, 2]) * 1.13)
            scene.render.resolution_x = 840
            scene.render.resolution_y = 1600
        scene.render.film_transparent = False
        for o in scene.objects:
            if o.type == "FONT":
                o.driver_remove("hide_render")
                o.hide_render = True
    else:
        raise ValueError("Unknown mode")
    bpy.context.view_layer.update()
    write_render(scene, mode)


if __name__ == "__main__":
    if sys.argv[1] == "build":
        if read("planes.json")["baseline"] != checked("parent.npz"):
            raise ValueError("Prior changed")
        notes = (
            NOTES
            + "\n\nSCENE PROPERTIES"
            + previous.NOTES.split("SCENE PROPERTIES", 1)[1]
            .replace("GOLD 04", "GOLD 05")
            .replace("The blue central surface is partial.", "The central surface is partial.")
        )
        build("gold06.blend", VERSIONS, notes, "sacrum", decorate, verify)
    else:
        render(sys.argv[1])
