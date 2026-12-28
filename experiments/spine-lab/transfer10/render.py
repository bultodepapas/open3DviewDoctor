"""Render only verified bone and disc objects from one private transfer review."""

import json
import os
import sys
import tempfile
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

LAB = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(LAB / "v10"), str(LAB / "v6")]
from portrait10 import check_png, finish
from validate_scene import checked, sha, world

SIZE = (920, 1060)
DEST = Path("portrait.png")
INPUTS = ("anatomia.blend", "guide.json", "reopened.json")


def load_verified():
    digests = {name: sha(checked(name)) for name in INPUTS}
    report = json.loads(Path("reopened.json").read_text())
    guide = json.loads(Path("guide.json").read_text())["parts"]
    if (
        report["hash"] != digests["anatomia.blend"]
        or report["inputs"]["guide.json"] != digests["guide.json"]
        or report["topology_verified"] is not True
        or report["status"] != "review_only"
        or report["has_collisions"] is not False
        or report["parts"] != len(guide)
        or set(report["mixes"]) != {"0.0", "0.5", "1.0"}
    ):
        raise ValueError("Unverified or conflicting review scene")
    for row in report["mixes"].values():
        if (
            row["passed"] is not True
            or row["between"]
            or set(row["self"]) != set(guide)
            or any(row["self"].values())
        ):
            raise ValueError("Missing or failed triangle check")
    bpy.ops.wm.open_mainfile(filepath=str(Path("anatomia.blend").resolve()), use_scripts=False)
    scene = bpy.context.scene
    if scene.get("V10_mix") != 1.0 or scene.get("MR_card") != 0:
        raise ValueError("Expected the candidate with reference planes hidden")
    return scene, guide, digests


def isolate(scene, guide):
    palette = {
        "bone": finish("Warm ivory", (0.78, 0.66, 0.51), 0.56),
        "disc": finish("Blue jade", (0.088, 0.40, 0.395), 0.4),
    }
    seen, show = set(), []
    for ob in scene.objects:
        ob.hide_render = True
        key = ob.get("Part")
        if key is None:
            continue
        if key in seen or key not in guide:
            raise ValueError("Unexpected part")
        seen.add(key)
        kind = guide[key]["kind"]
        if kind == "muscle":
            continue
        if kind not in palette or ob.type != "MESH" or ob.modifiers or not ob.material_slots:
            raise ValueError("Unrecognized anatomy or deformation")
        # Override object materials in memory. The mesh and all source geometry stay intact.
        for slot in ob.material_slots:
            slot.link = "OBJECT"
            slot.material = palette[kind]
        ob.hide_render = False
        show.append(ob)
    if seen != set(guide) or not show:
        raise ValueError("Incomplete part inventory")
    scene.update_tag()
    bpy.context.view_layer.update()
    deps = bpy.context.evaluated_depsgraph_get()
    for ob in show:
        if ob.data.shape_keys.evaluated_get(deps).key_blocks["V10 candidate"].value != 1.0:
            raise ValueError("Candidate driver is inactive")
    return np.concatenate([world(ob, deps) for ob in show]) / 1000


def compose(scene, points, pelvis):
    # In LPS, posterior is +Y and superior is +Z. The vector points towards the camera.
    axis = Vector((0.50, 1.0, 0.16) if pelvis else (0.88, -1.0, 0.13)).normalized()
    rotation = (-axis).to_track_quat("-Z", "Y")
    local = points @ np.array(rotation.to_matrix())
    centre = rotation @ Vector((local.min(0) + local.max(0)) / 2)
    extent = np.ptp(local, axis=0)
    scale = max(1.0, float(extent.max()) / 0.34)
    camera = bpy.data.cameras.new("Oblique review")
    camera.type = "ORTHO"
    camera.sensor_fit = "AUTO"
    camera.clip_start, camera.clip_end = 0.01, 5 * scale
    camera.ortho_scale = float(max(extent[:2] / SIZE) * max(SIZE) * 1.09)
    obj = bpy.data.objects.new(camera.name, camera)
    scene.collection.objects.link(obj)
    scene.camera = obj
    obj.location = centre + axis * (0.8 * scale)
    obj.rotation_euler = rotation.to_euler()
    scene.world = bpy.data.worlds.new("Slate ambient")
    scene.world.color = (0.10, 0.135, 0.18)

    def softbox(name, offset, watts, diameter, tint):
        lamp = bpy.data.lights.new(name, "AREA")
        lamp.shape = "DISK"
        lamp.size = diameter * scale
        lamp.energy = watts * scale**2
        lamp.color = tint
        light = bpy.data.objects.new(name, lamp)
        scene.collection.objects.link(light)
        light.location = centre + rotation @ (Vector(offset) * scale)
        light.rotation_euler = (centre - light.location).to_track_quat("-Z", "Y").to_euler()

    softbox("Soft key", (-0.30, 0.29, 0.30), 3.50, 0.24, (1.0, 0.95, 0.87))
    softbox("Low fill", (0.28, -0.12, 0.34), 0.92, 0.34, (0.73, 0.86, 1.0))
    softbox("Rim", (0.20, 0.15, -0.26), 2.75, 0.19, (0.76, 0.91, 1.0))
    softbox("Lower rim", (-0.19, -0.22, -0.23), 0.76, 0.21, (0.92, 0.96, 1.0))

    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 20
    scene.cycles.max_bounces = 4
    scene.cycles.use_denoising = True
    scene.render.threads_mode = "FIXED"
    scene.render.threads = 3
    scene.render.resolution_x, scene.render.resolution_y = SIZE
    scene.render.resolution_percentage = 100
    scene.render.pixel_aspect_x = scene.render.pixel_aspect_y = 1.0
    scene.render.use_border = False
    scene.render.film_transparent = True
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.color_depth = "8"
    scene.view_settings.view_transform = "AgX"


def render():
    scene, guide, digests = load_verified()
    compose(scene, isolate(scene, guide), any(k.startswith("hip_") for k in guide))
    with tempfile.TemporaryDirectory(dir=os.environ["TMPDIR"]) as temp:
        image = Path(temp) / DEST
        scene.render.filepath = str(image)
        if bpy.ops.render.render(write_still=True) != {"FINISHED"}:
            raise ValueError("Cycles render failed")
        check_png(image, SIZE)
        if any(sha(checked(name)) != digest for name, digest in digests.items()):
            raise ValueError("Input changed during rendering")
        os.link(image, DEST)
        with Path("portrait.png.sha256").open("x", encoding="ascii") as side:
            side.write(sha(DEST) + "\n")
        checked(DEST)
        print("Verified private RGBA portrait and framing", SIZE, flush=True)


if __name__ == "__main__":
    render()
