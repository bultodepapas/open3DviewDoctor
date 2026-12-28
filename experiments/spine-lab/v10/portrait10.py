"""Render the verified V10 endpoint in two orthographic views without saving scene changes."""

import json
import os
import struct
import sys
import tempfile
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "v6"))
from validate_scene import arrays, checked, sha, verify

GRID = Path.cwd().parent / "round7/planes.json"
# Camera axes are expressed in patient LPS. Blender uses metres in this scene.
VIEWS = {
    "portrait.png": ((1050, 1400), (1.0, -0.82, 0.15)),
    "detail.png": ((1280, 1120), (1.0, 0.58, 0.10)),
}


def load_verified():
    report = json.loads(checked("reopened.json").read_text())
    path = checked("anatomia.blend")
    if (
        sha(path) != report["hash"]
        or sha(checked("combined.npz")) != report["inputs"]["candidate"]
        or sha(checked(GRID)) != report["inputs"]["planes"]
    ):
        raise ValueError("Render inputs differ from the verified build")
    bpy.ops.wm.open_mainfile(filepath=str(path), use_scripts=False)
    sc = bpy.context.scene
    if sc.get("MR_review_build") != 10 or sc.get("V10_mix") != 1.0:
        raise ValueError("Expected the V10 endpoint")
    parts = arrays("combined.npz")
    print("Verified V10", verify(sc, parts, json.loads(GRID.read_text())), flush=True)
    return sc, parts, report["hash"]


def selections(parts):
    full = {k for k in parts if k.startswith(("vertebrae_", "intervertebral_disc_"))}
    lumbar = sorted(
        (k for k in full if k.startswith("vertebrae_L")),
        key=lambda k: int(k.removeprefix("vertebrae_L")),
    )
    lower = lumbar[-3:]
    levels = {k.removeprefix("vertebrae_") for k in lower}
    discs = {
        k for k in full if k.startswith("intervertebral_disc_") and set(k.split("_")[-2:]) <= levels
    }
    if "sacrum" not in parts or not discs:
        raise ValueError("Insufficient surfaces for the two views")
    return {"portrait.png": full | {"sacrum"}, "detail.png": set(lower) | discs}


def finish(name, tint, roughness):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*tint, 1)
    if not mat.node_tree:
        mat.use_nodes = True
    shader = mat.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*tint, 1)
    shader.inputs["Roughness"].default_value = roughness
    shader.inputs["Specular IOR Level"].default_value = 0.25
    return mat


def setup(sc, all_surfaces):
    # Presentation colors only. The source triangles, normals and shape keys are unchanged.
    bone = finish("Warm ivory", (0.78, 0.66, 0.51), 0.56)
    disc = finish("Blue jade", (0.088, 0.40, 0.395), 0.4)
    for ob in sc.objects:
        if ob.type != "CAMERA":
            ob.hide_render = True
        if ob.name in all_surfaces:
            if ob.modifiers or not ob.material_slots:
                raise ValueError("Unexpected anatomy object")
            for slot in ob.material_slots:
                slot.link = "OBJECT"
                slot.material = disc if ob.name.startswith("intervertebral_disc_") else bone

    sc.world = bpy.data.worlds.new("Slate ambient")
    sc.world.color = (0.10, 0.135, 0.18)
    camera = bpy.data.cameras.new("Study camera")
    camera.type = "ORTHO"
    camera.sensor_fit = "AUTO"
    camera.clip_start, camera.clip_end = 0.01, 5
    obj = bpy.data.objects.new(camera.name, camera)
    sc.collection.objects.link(obj)
    sc.camera = obj

    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = 20
    sc.cycles.max_bounces = 4
    sc.cycles.use_denoising = True
    sc.render.threads_mode = "FIXED"
    sc.render.threads = 3
    sc.render.resolution_percentage = 100
    sc.render.pixel_aspect_x = sc.render.pixel_aspect_y = 1.0
    sc.render.use_border = False
    sc.render.film_transparent = True
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGBA"
    sc.render.image_settings.color_depth = "8"


def compose(sc, parts, all_surfaces, show, size, direction):
    for name in all_surfaces:
        sc.objects[name].hide_render = name not in show
    for ob in sc.objects:
        if ob.type == "LIGHT":
            ob.hide_render = True

    # Ortho scale fits the longer frame axis. Include both image dimensions in the margin.
    points = np.concatenate([parts[k][0] for k in sorted(show)]) / 1000.0
    axis = Vector(direction).normalized()
    rotation = (-axis).to_track_quat("-Z", "Y")
    local = points @ np.array(rotation.to_matrix())
    center = rotation @ Vector((local.min(0) + local.max(0)) / 2)
    camera = sc.camera
    camera.location = center + axis * 0.8
    camera.rotation_euler = rotation.to_euler()
    camera.data.ortho_scale = float(max(np.ptp(local[:, :2], axis=0) / size) * max(size) * 1.09)
    sc.render.resolution_x, sc.render.resolution_y = size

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

    softbox("Soft key", (-0.30, 0.29, 0.30), 3.50, 0.24, (1.0, 0.95, 0.87))
    softbox("Low fill", (0.28, -0.12, 0.34), 0.92, 0.34, (0.73, 0.86, 1.0))
    softbox("Rim", (0.20, 0.15, -0.26), 2.75, 0.19, (0.76, 0.91, 1.0))
    softbox("Lower rim", (-0.19, -0.22, -0.23), 0.76, 0.21, (0.92, 0.96, 1.0))


def check_png(path, size):
    with path.open("rb") as f:
        header = f.read(26)
    if header[:8] != b"\x89PNG\r\n\x1a\n" or struct.unpack(">IIBB", header[16:]) != (*size, 8, 6):
        raise ValueError("Unexpected PNG dimensions or channels")
    image = bpy.data.images.load(str(path), check_existing=False)
    try:
        pixels = np.empty(size[0] * size[1] * 4, "f")
        image.pixels.foreach_get(pixels)
        alpha = pixels[3::4].reshape(size[1], size[0])
        if alpha.max() < 0.99 or alpha[[0, -1]].any() or alpha[:, [0, -1]].any():
            raise ValueError("Empty or cropped render")
    finally:
        bpy.data.images.remove(image)


def render():
    for name in VIEWS:
        if Path(name).exists() or Path(name + ".sha256").exists():
            raise FileExistsError(name)
    sc, parts, source_hash = load_verified()
    layers = selections(parts)
    full = layers["portrait.png"]
    setup(sc, full)
    with tempfile.TemporaryDirectory(dir=os.environ["TMPDIR"]) as temp:
        for name, (size, direction) in VIEWS.items():
            compose(sc, parts, full, layers[name], size, direction)
            path = Path(temp) / name
            sc.render.filepath = str(path)
            if bpy.ops.render.render(write_still=True) != {"FINISHED"}:
                raise ValueError("Render failed")
            check_png(path, size)
            print("Verified transparent PNG and framing", name, size, flush=True)
        if sha(checked("anatomia.blend")) != source_hash:
            raise ValueError("Source scene changed during rendering")
        for name in VIEWS:
            os.link(Path(temp) / name, Path.cwd() / name)
            with Path(name + ".sha256").open("x") as f:
                f.write(sha(name) + "\n")
            checked(name)


if __name__ == "__main__":
    render()
