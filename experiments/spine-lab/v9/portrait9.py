"""Render an isolated V9 endpoint portrait. All camera and lighting changes are session-local."""

import json
import struct
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "v6"))
from validate_scene import arrays, checked, sha, verify

SIZE = (1200, 1000)
OUTPUT = Path.cwd() / "portrait.png"
GRID = Path.cwd().parent / "round7/planes.json"


def load_verified():
    report = json.loads(checked("reopened.json").read_text())
    path = checked("anatomia.blend")
    if (
        sha(path) != report["hash"]
        or sha(checked("combined.npz")) != report["inputs"]["candidate"]
        or sha(checked(GRID)) != report["inputs"]["planes"]
    ):
        raise ValueError("Portrait inputs differ from the reopened scene")
    bpy.ops.wm.open_mainfile(filepath=str(path), use_scripts=False)
    sc = bpy.context.scene
    if sc.get("MR_review_build") != 9 or sc.get("V9_mix") != 1.0:
        raise ValueError("Expected the saved V9 endpoint")
    parts = arrays("combined.npz")
    verification = verify(sc, parts, json.loads(GRID.read_text()))
    print("Verified portrait endpoint", verification, flush=True)
    return sc, parts, report["hash"]


def finish(name, tint, roughness):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*tint, 1)
    if not mat.node_tree:
        mat.use_nodes = True
    bs = mat.node_tree.nodes.get("Principled BSDF")
    bs.inputs["Base Color"].default_value = (*tint, 1)
    bs.inputs["Roughness"].default_value = roughness
    bs.inputs["Specular IOR Level"].default_value = 0.25
    return mat


def isolate(sc, parts):
    lumbar = sorted(k for k in parts if k.startswith("vertebrae_L"))[-3:]
    prefixes = tuple("intervertebral_disc_" + k.split("_")[-1] + "_" for k in lumbar)
    discs = [k for k in parts if k.startswith(prefixes)]
    if not lumbar or not discs or "sacrum" not in parts:
        raise ValueError("Insufficient coverage for the portrait")
    show = [*lumbar, *discs, "sacrum"]
    bone = finish("Studio ivory", (0.75, 0.61, 0.45), 0.58)
    disc = finish("Studio jade", (0.10, 0.39, 0.38), 0.42)
    for ob in sc.objects:
        if ob.type in {"MESH", "CURVE", "LIGHT"}:
            ob.hide_render = ob.name not in show
        if ob.name in show:
            if ob.modifiers or not ob.material_slots:
                raise ValueError("Unexpected anatomy object")
            for slot in ob.material_slots:
                slot.link = "OBJECT"
                slot.material = disc if ob.name in discs else bone
    return np.concatenate([parts[k][0] for k in show]) / 1000.0


def studio(sc, points):
    # Fit the full projected silhouette in the orthographic frame, allowing space for the rim.
    axis = Vector((1.0, -0.72, 0.24)).normalized()
    rotation = (-axis).to_track_quat("-Z", "Y")
    local = points @ np.array(rotation.to_matrix())
    center = rotation @ Vector((local.min(0) + local.max(0)) / 2)
    aspect = SIZE[0] / SIZE[1]
    size = max(np.ptp(local[:, 0]), np.ptp(local[:, 1]) * aspect) * 1.09
    camera = bpy.data.cameras.new("Orthographic detail")
    camera.type = "ORTHO"
    camera.ortho_scale = float(size)
    camera.clip_start, camera.clip_end = 0.01, 5
    obj = bpy.data.objects.new(camera.name, camera)
    sc.collection.objects.link(obj)
    obj.location = center + axis * 0.8
    obj.rotation_euler = rotation.to_euler()
    sc.camera = obj

    sc.world = bpy.data.worlds.new("Soft studio ambient")
    sc.world.color = (0.12, 0.15, 0.19)

    def softbox(name, offset, watts, diameter, tint):
        lamp = bpy.data.lights.new(name, "AREA")
        lamp.shape = "DISK"
        lamp.size = diameter
        lamp.energy = watts
        lamp.color = tint
        light = bpy.data.objects.new(name, lamp)
        sc.collection.objects.link(light)
        light.location = center + rotation @ Vector(offset)
        light.rotation_euler = (center - light.location).to_track_quat("-Z", "Y").to_euler()

    softbox("Upper key", (-0.30, 0.31, 0.28), 3.5, 0.21, (1.0, 0.94, 0.86))
    softbox("Cool fill", (0.28, -0.08, 0.31), 0.90, 0.34, (0.73, 0.86, 1.0))
    softbox("Edge separation", (0.18, 0.16, -0.24), 2.65, 0.18, (0.80, 0.92, 1.0))


def render():
    if OUTPUT.exists():
        raise FileExistsError(OUTPUT)
    sc, parts, source_hash = load_verified()
    studio(sc, isolate(sc, parts))
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = 20
    sc.cycles.max_bounces = 4
    sc.cycles.use_denoising = True
    sc.render.threads_mode = "FIXED"
    sc.render.threads = 4
    sc.render.resolution_x, sc.render.resolution_y = SIZE
    sc.render.resolution_percentage = 100
    sc.render.pixel_aspect_x = sc.render.pixel_aspect_y = 1.0
    sc.render.use_border = False
    sc.render.film_transparent = True
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGBA"
    sc.render.image_settings.color_depth = "8"
    sc.render.filepath = str(OUTPUT)
    if bpy.ops.render.render(write_still=True) != {"FINISHED"}:
        raise ValueError("Render failed")
    with OUTPUT.open("rb") as f:
        header = f.read(26)
    if (
        header[:8] != b"\x89PNG\r\n\x1a\n"
        or struct.unpack(">IIBB", header[16:]) != (*SIZE, 8, 6)
        or sha(checked("anatomia.blend")) != source_hash
    ):
        raise ValueError("Unexpected PNG or scene changed")
    with Path(str(OUTPUT) + ".sha256").open("x") as f:
        f.write(sha(OUTPUT) + "\n")
    print("Verified transparent PNG format and source digest", SIZE, flush=True)


if __name__ == "__main__":
    render()
