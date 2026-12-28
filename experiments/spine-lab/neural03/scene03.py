"""Extend an isolated GOLD 03 copy in Blender. Guide meshes never acquire a Part ID."""

import json
import os
import sys
import tempfile
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "gold"))
import studio_gold as studio

# isort: split
from studio13 import anatomy, arrays, checked, drive, seal, set_control, sha, store, world
from studio_neural import add_gate

NOTES = """GOLD 03    /    NEURAL REVIEW    /    Private experimental illustration

Gold paths are hypotheses for the course of lumbar bundles. Only a few
sample locations have paired sagittal contrast. Blue-grey paths are
schematic. Nothing here identifies an individual nerve, ganglion, side,
contact or clinical finding. A and B are drawing labels. The number, width,
intracanal arrangement and ends are illustrative. Keep scripts disabled.

Scene Properties > Custom Properties
Root_view     0 Off   1 Paths with paired samples   2 Include schematic
Exit_level    0 All   1 to 5 Lumbar exit level    6 Caudal guide fragments
Neural_view   0 With spine   1 Isolate   2 Original axial observations only
Model_view    1 returns to the earlier comparison and hides all guides.
Use MR_card with Solid > Texture for acquired planes. The listed pairs
are T1 and T2 at nearby positions. Each trajectory has its own record.
Open the local HTML for exact plane intersections and clean MR cards.

"""


def read(file):
    checked(file)
    return json.loads(Path(file).read_bytes())


def draw(scene, parts, audit):
    layer = studio.group(scene.collection, "07 · Hypothetical neural paths")
    studio.control(scene, "Root_view", 2, "0 Off | 1 Paired samples | 2 Include schematic")
    studio.control(scene, "Exit_level", 6, "0 All | 1-5 Lumbar level | 6 Caudal illustrations")
    notes = []
    for key, item in audit["records"].items():
        pairs = item["pairs"]
        name = "Guide · " + key
        color = (1.0, 0.73, 0.27) if pairs else (0.59, 0.71, 0.79)
        anatomy(layer, name, {"color": color, "label": name}, parts[key])
        ob = layer.objects[name]
        del ob["Part"]
        ob["Guide"] = key
        ob["Origin"] = "Illustration only. No tissue identification."
        ob["Paired_cards"] = "   ".join(f"{a:03} / {b:03}" for a, b in pairs) or "None"
        ob["Audit_SHA256"] = checked("audit.json")
        notes.append(key + "   " + ob["Paired_cards"])
        for prop in ("hide_render", "hide_viewport"):
            drive(scene, ob, prop, "Root_view", "setting < " + ("1" if pairs else "2"))
        add_gate(scene, ob, "Neural_view", "neural", " or neural == 2")
        add_gate(scene, ob, "Model_view", "version", " or version != 0")
        add_gate(scene, ob, "Disc_view", "section", " or section != 0")
        add_gate(
            scene, ob, "Exit_level", "segment", f" or (segment != 0 and segment != {item['level']})"
        )
    set_control(scene, "Root_view", 2)
    set_control(scene, "Neural_view", 1)
    scene.name = "GOLD 03 · Illustrative lumbar paths"
    text = bpy.data.texts["START HERE"]
    text.from_string(NOTES + "\n".join(notes) + "\n\n" + text.as_string())
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                space = area.spaces.active
                space.shading.color_type = "MATERIAL"
                space.overlay.show_overlays = False
                space.region_3d.view_rotation = Vector((-0.2, -1, -0.05)).to_track_quat("-Z", "Y")
                space.region_3d.view_location = Vector(
                    np.vstack([v for v, f in parts.values()]).mean(0) / 1000
                )
                space.region_3d.view_distance = 0.34


def verify(scene, parts, audit):
    objs = {o["Guide"]: o for o in scene.objects if "Guide" in o}
    if (
        objs.keys() != parts.keys()
        or scene["Root_view"] != 2
        or scene["Neural_view"] != 1
        or not bpy.data.texts["START HERE"].as_string().startswith(NOTES)
    ):
        raise ValueError("Different default")
    for view, level, focus, model, sec in [
        (2, 0, 1, 0, 0),
        (1, 0, 0, 0, 0),
        (0, 0, 0, 0, 0),
        (2, 0, 2, 0, 0),
        (2, 0, 0, 1, 0),
        (2, 0, 0, 0, 1),
        *((2, i, 1, 0, 0) for i in range(1, 7)),
    ]:
        for name, value in zip(
            ("Root_view", "Exit_level", "Neural_view", "Model_view", "Disc_view"),
            (view, level, focus, model, sec),
            strict=True,
        ):
            set_control(scene, name, value)
        for key, o in objs.items():
            row = audit["records"][key]
            visible = bool(
                view
                and (view == 2 or row["pairs"])
                and not model
                and focus != 2
                and not sec
                and level in (0, row["level"])
            )
            if o.visible_get() != visible or o.hide_render == visible or "Part" in o:
                raise ValueError("Guide visibility mismatch")
    set_control(scene, "Exit_level", 0)
    set_control(scene, "Neural_view", 0)
    deps = set_control(scene, "Show_context", 1)
    parent = arrays("gold.npz")
    base = {o["Part"]: o for o in scene.objects if o.get("Version") == "GOLD 03" and "Part" in o}
    if base.keys() != parent.keys():
        raise ValueError("Parent changed")
    errors = {}
    trees = {}
    for k, o in {**objs, **base}.items():
        v, f = (parts if k in parts else parent)[k]
        actual = world(o, deps)
        mesh = o.evaluated_get(deps).data
        faces = np.empty(f.shape, "i")
        mesh.loops.foreach_get("vertex_index", faces.ravel())
        err = float(np.linalg.norm(actual - v, axis=1).max())
        if not err <= studio.TOLERANCE_MM or not np.array_equal(faces, f) or not o.visible_get():
            raise ValueError("World coordinates or triangle order changed")
        errors[k] = err
        if k in parts or o.get("kind") in ("disc", "bone") or k == "spinal_cord":
            tree = BVHTree.FromPolygons(actual.tolist(), faces.tolist(), all_triangles=True)
            for key, prev in trees.items():
                if (k in parts or key in parts) and tree.overlap(prev):
                    raise ValueError("Solid overlap " + k + " " + key)
            if k in parts:
                trees[k] = tree
    cards = [o for o in scene.objects if "MR_index" in o]
    guide = read("guide.json")
    if len(cards) != len(guide["cards"]):
        raise ValueError("Missing cards")
    for i in {i for r in audit["records"].values() for pair in r["pairs"] for i in pair}:
        set_control(scene, "MR_card", i)
        if [o["MR_index"] for o in cards if o.visible_get()] != [i]:
            raise ValueError("Missing source")
    return {
        "verified": True,
        "errors": errors,
        "cards": len(cards),
        "parent_parts": len(base),
        "guides": len(objs),
    }


def build():
    basis = read("basis.json")
    for file, digest in basis["files"].items():
        if checked(file) != digest:
            raise ValueError("Mismatched parent")
    audit = read("audit.json")
    if (
        audit["guides"] != checked("guides.json")
        or read("guides.json")["geometry"] != checked("guides.npz")
        or read("guides.json")["basis"] != checked("basis.json")
    ):
        raise ValueError("Unbound audit")
    parts = arrays("guides.npz")
    scene = studio.open_default(Path("gold.blend"))
    draw(scene, parts, audit)
    with tempfile.TemporaryDirectory(dir=os.environ["TMPDIR"]) as tmp:
        path = Path(tmp) / "neural.blend"
        bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True, relative_remap=False)
        bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=True, use_scripts=False)
        report = verify(bpy.context.scene, parts, audit)
        report.update(hash=sha(path), parent=checked("gold.blend"), audit=checked("audit.json"))
        os.link(path, path.name)
        seal(path.name)
        store("checked.json", report)


def render(mode):
    from render import check_png

    result = read("checked.json")
    if not result["verified"] or checked("neural.blend") != result["hash"]:
        raise ValueError("Unchecked scene")
    bpy.ops.wm.open_mainfile(
        filepath=str(Path("neural.blend").resolve()), load_ui=True, use_scripts=False
    )
    scene = bpy.context.scene
    isolated = mode == "paths"
    detail = mode == "detail"
    deps = set_control(scene, "Neural_view", int(isolated))
    focus = []
    for o in scene.objects:
        if ("Guide" in o and (not detail or o["Guide"].startswith(("L4", "L5")))) or (
            not detail and "Part" in o and not o.hide_render
        ):
            focus.append(world(o, deps))
        if o.get("Version") == "GOLD 03":
            if o.get("Part") == "spinal_canal":
                o.driver_remove("hide_render")
                o.hide_render = True
            elif o.get("kind") == "bone":
                bs = o.data.materials[0].node_tree.nodes["Principled BSDF"]
                bs.inputs["Alpha"].default_value = 0.26 if not detail else 0.39
        if "Guide" in o:
            bs = o.data.materials[0].node_tree.nodes["Principled BSDF"]
            bs.inputs["Emission Color"].default_value = bs.inputs["Base Color"].default_value
            bs.inputs["Emission Strength"].default_value = 0.18
    direction = (0.13, 1, 0.04) if isolated else (1, -0.43, 0.06) if detail else (0.55, -1, 0.06)
    cam = scene.camera
    axis = Vector(direction).normalized()
    rotation = (-axis).to_track_quat("-Z", "Y")
    points = np.vstack(focus) / 1000
    if detail:
        points = points[(points[:, 2] < 0.035) & (points[:, 0] > 0.015)]
    local = points @ np.asarray(rotation.to_matrix())
    centre = rotation @ Vector((local.min(0) + local.max(0)) / 2)
    extent = np.ptp(local, axis=0)
    w, h = (1060, 1280) if detail else (860, 1600) if isolated else (980, 1550)
    scene.render.resolution_x, scene.render.resolution_y = w, h
    cam.data.ortho_scale = float(
        max(extent[0] * h / w, extent[1]) * (1.25 if detail else 1.09 if isolated else 1.07)
    )
    cam.location = centre + axis * 0.8
    cam.rotation_euler = rotation.to_euler()
    scene.cycles.samples = 14
    scene.cycles.transparent_max_bounces = 16
    with tempfile.TemporaryDirectory(dir=os.environ["TMPDIR"]) as tmp:
        p = Path(tmp) / (mode + ".png")
        scene.render.filepath = str(p)
        if bpy.ops.render.render(write_still=True) != {"FINISHED"}:
            raise ValueError("Failed to render")
        if detail:
            # An intentional detail extends outside the frame.
            image = bpy.data.images.load(str(p), check_existing=False)
            pix = np.empty(4 * w * h, "f")
            image.pixels.foreach_get(pix)
            if (
                tuple(image.size) != (w, h)
                or not np.isfinite(pix).all()
                or np.count_nonzero(pix[3::4] > 0.9) < 500
            ):
                raise ValueError("Empty zoom")
            bpy.data.images.remove(image)
        else:
            check_png(p, (w, h))
        os.link(p, p.name)
        seal(p.name)


if __name__ == "__main__":
    if sys.argv[1] == "build":
        build()
    else:
        render(sys.argv[1])
