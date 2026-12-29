"""Build in the isolated workspace. No automatic execution in the saved file."""

import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "gold04"))
import scene04 as base
from scene04 import checked, material, plate, read, set_control, studio

VERSIONS = ("GOLD 05", "GOLD 04")
NOTES = """GOLD 05   /   POSTERIOR REVIEW   /   Experimental illustration

The warm ochre faces identify a local, uncertain surface proposal.
Toggle Model_view to inspect the previous model from the same viewpoint.
Section_view 2 replaces bone outlines with the earlier sacrum in pink.
A gap or an apparent connection can be a segmentation artefact.
The posterior midline remains unresolved. No mirrored geometry was added.
The original template includes packed images. These are private.
""" + base.NOTES.split("Private illustration", 1)[1].replace(
    "Earlier GOLD 03", "Earlier GOLD 04"
).replace("Include earlier disc outline", "Prior sacrum instead of bone layer")


def decorate(scene, inputs):
    current, prior, _, _ = inputs
    obj = next(
        o for o in scene.objects if o.get("Version") == VERSIONS[0] and o.get("Part") == "sacrum"
    )
    v, f = current["sacrum"]

    def rows(p):
        return np.ascontiguousarray(p, dtype="f8").view("V24").ravel()

    changed = ~np.isin(rows(v), rows(prior["sacrum"][0]))
    if not changed.any():
        raise ValueError("No change")
    name = "Local proposal / uncertain"
    obj.vertex_groups.new(name=name).add(np.flatnonzero(changed).tolist(), 1.0, "REPLACE")
    obj["Review"] = obj["scope"] = "Ochre faces mark the local proposal. Midline unresolved."
    mesh = obj.data
    mat = material(name)
    mat.diffuse_color = (0.72, 0.43, 0.19, 1.0)
    mat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = mat.diffuse_color
    mesh.materials.append(mat)
    ids = np.empty(len(f), dtype="i")
    mesh.polygons.foreach_get("material_index", ids)
    ids[(ids == 0) & (changed[f].sum(1) >= 2)] = len(mesh.materials) - 1
    mesh.polygons.foreach_set("material_index", ids)
    mesh.update()
    scene["Status"] = "Experimental local sacrum proposal. Compare to parent and native slices."
    for obj in scene.objects:
        if obj.type == "FONT" and obj.name.startswith("Assembly scope"):
            obj.data.body = "GOLD 05   /   ILLUSTRATION   /   PARTIAL COVERAGE\nOchre = proposal   Slate = limits   Blue = proxy"
    scene.id_properties_ui("Section_view").update(
        description="0 Clean | 1 Current | 2 Prior sacrum instead of current bones"
    )
    for ob in scene.objects:
        if ob.get("Group") == "Bone":
            base.add_gate(scene, ob, "Section_view", "previous", " or previous == 2")
    focus = Vector(np.asarray(read("inputs.json")["focus"]) * 0.001)
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                view = area.spaces.active.region_3d
                view.view_perspective = "ORTHO"
                view.view_rotation = Vector((0, -1, 0)).to_track_quat("-Z", "Y")
                view.view_location = focus + Vector((-0.011, 0, 0.006))
                view.view_distance = 0.148


def check_swap(scene):
    rows = read("planes.json")["sections"]
    set_control(scene, "Section_view", 2)
    for row in rows:
        set_control(scene, "MR_card", row["n"])
        visible = [
            o["Group"]
            for o in scene.objects
            if o.get("Group") in ("Prior", "Bone") and (o.visible_get() or not o.hide_render)
        ]
        if visible != (["Prior"] if "Prior" in row["groups"] else []):
            raise ValueError("Stale bone layer")
    return {"prior_checked": len(rows)}


def render(mode):
    report = read("checked.json")
    if not report["verified"] or report["hash"] != checked("gold05.blend"):
        raise ValueError("Unverified scene")
    scene = studio.open_default(Path("gold05.blend"))
    cfg = read("inputs.json")
    if mode in ("section", "baseline"):
        cards = read("guide.json")["cards"]
        i, c = next(
            (i, c)
            for i, c in enumerate(cards, 1)
            if c["series"] == "cross" and c["slice"] == cfg["request"]["slice"]
        )
        set_control(scene, "Section_view", 2 if mode == "baseline" else 1)
        plate.zoom(scene, c, i, cfg["request"]["pixel"])
    elif mode in ("posterior", "previous"):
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
        scene.render.film_transparent = False
        for o in scene.objects:
            if o.type == "FONT":
                o.driver_remove("hide_render")
                o.hide_render = True
    else:
        raise ValueError("Unknown mode")
    bpy.context.view_layer.update()
    base.write_render(scene, mode)


if __name__ == "__main__":
    if sys.argv[1] == "build":
        if read("planes.json")["baseline"] != checked("parent.npz"):
            raise ValueError("Prior changed")
        base.build("gold05.blend", VERSIONS, NOTES, "sacrum", decorate, check_swap)
    else:
        render(sys.argv[1])
