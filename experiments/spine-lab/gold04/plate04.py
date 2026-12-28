"""Synchronise the camera, packed slice, overlays and render visibility."""

import bpy
import numpy as np
from mathutils import Matrix, Vector
from studio13 import drive, set_control, world
from studio_neural import add_gate


def frame(card):
    M = np.asarray(card["matrix"])
    x = Vector(M[:3, 0]).normalized()
    y = -Vector(M[:3, 1]).normalized()
    z = x.cross(y).normalized()
    transform = Matrix((x, y, z)).transposed().to_4x4()
    centre = (np.array(card["size"]) - 1) * 0.5
    transform.translation = Vector((M[:3, :2] @ centre + M[:3, 3]) * 0.001) + z * 0.8
    return transform


def position(scene, group, cards):
    cam = scene.camera
    cam.data.type = "ORTHO"
    cam.data.shift_x = cam.data.shift_y = 0
    cam.data.clip_start = 0.005
    scene.render.resolution_x = scene.render.resolution_y = 1450
    scene.render.resolution_percentage = 100
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = 0
    scene.view_settings.gamma = 1
    scene.render.film_transparent = True
    for light in bpy.data.lights:
        light.energy *= 0.62
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.file_format = "PNG"
    deps = set_control(scene, "MR_card", 0)
    p = (
        np.vstack([world(o, deps) for o in scene.objects if "Part" in o and not o.hide_render])
        * 0.001
    )
    axis = Vector((0.79, -1, 0.07)).normalized()
    rot = (-axis).to_track_quat("-Z", "Y")
    xyz = p @ np.asarray(rot.to_matrix())
    cam.location = rot @ Vector((xyz.min(0) + xyz.max(0)) * 0.5) + axis * 0.8
    cam.rotation_euler = rot.to_euler()
    default = np.ptp(xyz, axis=0)[:2].max() * 1.13
    plates = {o["MR_index"]: o for o in scene.objects if "MR_index" in o}
    scales = []
    for i, card in enumerate(cards, 1):
        drive(scene, plates[i], "hide_render", "MR_card", f"setting != {i}")
        target = bpy.data.objects.new(f"Frame {i:03}", None)
        group.objects.link(target)
        target.matrix_world = frame(card)
        target.hide_select = target.hide_render = True
        target.empty_display_size = 0.0001
        target.hide_set(True)
        c = cam.constraints.new("COPY_TRANSFORMS")
        c.target = target
        drive(scene, c, "influence", "MR_card", f"1 if setting == {i} else 0")
        scales.append(
            float(np.max(np.linalg.norm(np.array(card["matrix"])[:3, :2], axis=0) * card["size"]))
            * 0.00104
        )
    for obj in scene.objects:
        if "Atlas" in obj:
            add_gate(scene, obj, "MR_card", "plane", " or plane != 0")
    # An identity driver with piecewise-linear keys indexed by integer card.
    drive(scene, cam.data, "ortho_scale", "MR_card", "setting")
    curve = cam.data.animation_data.drivers.find("ortho_scale")
    for modifier in list(curve.modifiers):
        curve.modifiers.remove(modifier)
    curve.keyframe_points.clear()
    curve.keyframe_points.add(len(cards) + 1)
    for i, s in enumerate([default, *scales]):
        pt = curve.keyframe_points[i]
        pt.co = (i, s)
        pt.interpolation = "LINEAR"
    curve.update()


def check_frame(scene, deps, card):
    cam = scene.camera.evaluated_get(deps)
    if not np.allclose(np.asarray(cam.matrix_world), np.asarray(frame(card)), atol=0.000002):
        raise ValueError("Wrong camera pose")
    target = (
        np.max(np.linalg.norm(np.array(card["matrix"])[:3, :2], axis=0) * card["size"]) * 0.00104
    )
    if abs(cam.data.ortho_scale - target) > 1e-5:
        raise ValueError(f"Wrong scale {cam.data.ortho_scale} expected {target}")
    for o in scene.objects:
        if o.type in {"CURVE", "MESH", "VOLUME"} and o.hide_render == o.visible_get():
            raise ValueError("Visibility mismatch " + o.name)


def zoom(scene, card, index, centre):
    # Change framing of the preview only. Leave the saved file unmodified.
    cam = scene.camera
    set_control(scene, "MR_card", index)
    target = cam.constraints[index - 1].target
    M = np.array(card["matrix"])
    target.location += Vector(
        M[:3, :2] @ (np.asarray(centre) - (np.array(card["size"]) - 1) * 0.5) * 0.001
    )
    cam.data.driver_remove("ortho_scale")
    cam.data.ortho_scale = 0.086
    bpy.context.view_layer.update()


def legend(scene, group):
    from studio12 import material

    cam = scene.camera
    bpy.context.view_layer.update()
    size = cam.data.ortho_scale
    ink = material("Assembly legend")
    ink.diffuse_color = (0.39, 0.58, 0.76, 1.0)
    shader = ink.node_tree.nodes["Principled BSDF"]
    shader.inputs["Base Color"].default_value = (0.0, 0.0, 0.0, 1.0)
    shader.inputs["Emission Color"].default_value = ink.diffuse_color
    shader.inputs["Emission Strength"].default_value = 1.0
    text = bpy.data.curves.new("Review scope", "FONT")
    text.body = "ILLUSTRATION    /    PARTIAL COVERAGE\nSlate = limits    Blue = proxy    Signals unassigned"
    text.size = 0.018 * size
    text.align_x = "CENTER"
    text.space_line = 1.2
    text.materials.append(ink)
    obj = bpy.data.objects.new("Assembly scope / camera", text)
    group.objects.link(obj)
    obj.parent = cam
    obj.location = (0, 0.472 * size, -0.52)
    obj.visible_shadow = False
    obj.hide_set(True)
    obj.hide_select = True
    for prop in ("hide_render", "hide_viewport"):
        drive(scene, obj, prop, "MR_card", "setting != 0")
