"""Render a private close-up from the reopened V7 mesh. Leave the scene unchanged."""

import json
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "v6"))
from validate_scene import arrays, checked, sha, verify

scene_file = checked("anatomia.blend")
if sha(scene_file) != json.loads(checked("reopened.json").read_text())["hash"]:
    raise ValueError("Unverified model")
bpy.ops.wm.open_mainfile(filepath=str(scene_file), use_scripts=False)
sc = bpy.context.scene
parts = arrays("combined.npz")
verify(sc, parts, json.loads(checked("planes.json").read_text()))
lower = sorted(k for k in parts if k.startswith("vertebrae_L"))[-2:]
discs = sorted(k for k in parts if k.startswith("intervertebral_disc_L"))[-3:]
show = lower + discs + ["sacrum"]
for ob in sc.objects:
    if ob.type in ("MESH", "CURVE"):
        ob.hide_render = ob.name not in show
sc.render.resolution_x = 1200
sc.render.resolution_y = 1000
sc.render.resolution_percentage = 100
sc.render.engine = "CYCLES"
sc.cycles.samples = 24
sc.render.threads_mode = "FIXED"
sc.render.threads = 4
sc.render.film_transparent = True
sc.render.image_settings.file_format = "PNG"
sc.render.image_settings.color_mode = "RGBA"
points = np.concatenate([parts[k][0] for k in show]) / 1000.0
direction = Vector((1, -0.62, 0.28)).normalized()
cam = sc.camera
rot = (-direction).to_track_quat("-Z", "Y")
local = points @ np.array(rot.to_matrix())
centre = Vector((local.min(0) + local.max(0)) / 2)
cam.location = rot @ centre + direction * 0.8
cam.rotation_euler = rot.to_euler()
cam.data.ortho_scale = max(np.ptp(local, axis=0)[:2] * np.array([1, 1.2])) * 1.08
sc.render.filepath = "//portrait.png"
bpy.ops.render.render(write_still=True)
