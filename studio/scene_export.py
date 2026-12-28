# SPDX-License-Identifier: GPL-3.0-or-later
"""Save a portable review scene, reopen it and check its mesh buffers and packed cards."""

import json
import struct
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))

from kit import geometry

VIEWS = {
    "anterior": (0, -1, 0),
    "posterior": (0, 1, 0),
    "left": (1, 0, 0),
    "right": (-1, 0, 0),
    "superior": (0, 0, 1),
    "inferior": (0, 0, -1),
}


def colours():
    with open("model.glb", "rb") as f:
        f.seek(12)
        length, _ = struct.unpack("<II", f.read(8))
        data = json.loads(f.read(length))
    return {m["name"]: m["pbrMetallicRoughness"]["baseColorFactor"] for m in data["materials"]}


def collection(name):
    group = bpy.data.collections.get(name)
    if group is None:
        group = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(group)
    return group


def part(node, colour, plan):
    name, facts = node.key, node.extras
    family = {"groups": facts.get("group") or "Other", "parts": name, "state": facts["state"]}
    mesh = bpy.data.meshes.new(name)
    mesh.vertices.add(len(node.points))
    mesh.vertices.foreach_set("co", np.asarray(node.points, dtype=np.float32).ravel())
    mesh.loops.add(node.triangles.size)
    mesh.loops.foreach_set("vertex_index", np.asarray(node.triangles, dtype=np.int32).ravel())
    mesh.polygons.add(node.n_triangles)
    mesh.polygons.foreach_set("loop_start", np.arange(node.n_triangles, dtype=np.int32) * 3)
    mesh.polygons.foreach_set("use_smooth", np.ones(node.n_triangles, dtype=bool))
    mesh.update(calc_edges=True)
    obj = bpy.data.objects.new(name, mesh)
    collection(str(family[plan["layout"]])).objects.link(obj)
    obj["structure_key"] = name
    for key in ("name_en", "name_es", "state", "tier", "partial"):
        obj[key] = facts[key]
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    shader = mat.node_tree.nodes.get("Principled BSDF")
    kind = plan["material"]
    mat.diffuse_color = (0.66, 0.74, 0.82, 1.0) if kind == "clay" else colour
    shader.inputs["Base Color"].default_value = mat.diffuse_color
    shader.inputs["Roughness"].default_value = 0.42
    if kind == "glass":
        shader.inputs["Transmission Weight"].default_value = 0.82
        shader.inputs["IOR"].default_value = 1.32
        shader.inputs["Roughness"].default_value = 0.14
    mesh.materials.append(mat)


def card(index, corners, projection, visible):
    title = "2D projection - no depth or scale" if projection else f"Source slice {index + 1}"
    pixels = np.load(f"card{index}.npy", allow_pickle=False)
    height, width = pixels.shape
    image = bpy.data.images.new(title, width, height, alpha=False)
    rgba = np.ones((height, width, 4), dtype=np.float32)
    rgba[:, :, :3] = pixels[:, :, None]
    image.pixels.foreach_set(rgba.ravel())
    image.update()
    image.pack()
    mesh = bpy.data.meshes.new(title)
    mesh.from_pydata(corners, [], [(0, 1, 2, 3)])
    mesh.update()
    uv = mesh.uv_layers.new()
    for point, coords in zip(uv.data, [(0, 0), (1, 0), (1, 1), (0, 1)], strict=True):
        point.uv = coords
    obj = bpy.data.objects.new(title, mesh)
    obj["card_index"] = index
    group = collection("Image references")
    group.objects.link(obj)
    group.hide_render = group.hide_viewport = not visible
    mat = bpy.data.materials.new(title)
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    nodes.clear()
    texture = nodes.new("ShaderNodeTexImage")
    texture.image = image
    texture.interpolation = "Closest"
    nodes.active = texture
    emission = nodes.new("ShaderNodeEmission")
    links.new(texture.outputs["Color"], emission.inputs["Color"])
    links.new(emission.outputs[0], nodes.new("ShaderNodeOutputMaterial").inputs[0])
    mesh.materials.append(mat)


def reference_axes(corners):
    a, b, _, d = map(Vector, corners)
    right, up = (b - a).normalized(), (d - a).normalized()
    normal = right.cross(up).normalized()
    return Matrix((right, normal.cross(right), normal)).transposed()


def setup(scene, plan, centre, span, projection, reference):
    scene.unit_settings.system = "NONE" if projection else "METRIC"
    scene.render.resolution_x = scene.render.resolution_y = 1400
    scene.render.resolution_percentage = 100
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 32
    scene.world = bpy.data.worlds.new("Studio")
    scene.world.color = (0.045, 0.065, 0.095)
    rig = collection("Cameras and lighting")
    views = ["reference"] if reference is not None else plan["views"]
    for i, view in enumerate(views):
        direction = reference.col[2] if reference is not None else Vector(VIEWS[view])
        cam = bpy.data.cameras.new(view)
        cam.type = "ORTHO"
        cam.ortho_scale = span * plan["frame_percent"] / 100
        cam.clip_start = 0.0001
        camera = bpy.data.objects.new(view, cam)
        rig.objects.link(camera)
        camera.location = centre + direction * span * 3
        camera.rotation_euler = (
            reference.to_euler()
            if reference is not None
            else (-direction).to_track_quat("-Z", "Y").to_euler()
        )
        scene.timeline_markers.new(view, frame=i + 1).camera = camera
        if i == 0:
            scene.camera = camera
    scene.frame_end = len(views)
    scene.frame_set(1)
    if reference is None:
        for i, direction in enumerate(((1, -2, 2), (-2, -1, 0.5), (0, 2, 1))):
            lamp = bpy.data.lights.new(f"Softbox {i + 1}", "AREA")
            lamp.energy = (150, 65, 110)[i] * span**2
            lamp.size = span * 1.8
            light = bpy.data.objects.new(lamp.name, lamp)
            rig.objects.link(light)
            light.location = centre + Vector(direction) * span
            light.rotation_euler = (-Vector(direction)).to_track_quat("-Z", "Y").to_euler()
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                space = area.spaces.active
                space.overlay.show_overlays = False
                space.shading.color_type = "TEXTURE" if reference is not None else "MATERIAL"
                space.shading.light = "FLAT" if reference is not None else "STUDIO"
                space.clip_start = 0.0001
                space.region_3d.view_location = centre
                space.region_3d.view_distance = span * 1.6
                space.region_3d.view_perspective = "CAMERA"


def verify(nodes, cards, plan, reference, span):
    scene = bpy.context.scene
    views = ["reference"] if reference is not None else plan["views"]
    markers = sorted(scene.timeline_markers, key=lambda marker: marker.frame)
    if [m.camera.name for m in markers] != views:
        raise ValueError("camera sequence changed")
    for marker in markers:
        camera = marker.camera
        if not np.isclose(camera.data.ortho_scale, span * plan["frame_percent"] / 100):
            raise ValueError("camera framing changed")
        direction = camera.matrix_world.to_3x3() @ Vector((0, 0, 1))
        expected = reference.col[2] if reference is not None else VIEWS[camera.name]
        if not np.allclose(direction, expected, atol=1e-6):
            raise ValueError("camera orientation changed")
    seen = set()
    placed_cards = set()
    for obj in bpy.context.scene.objects:
        if obj.type != "MESH":
            continue
        if "card_index" in obj:
            index = obj["card_index"]
            actual = np.array([obj.matrix_world @ v.co for v in obj.data.vertices])
            if geometry.largest_offset_m(actual, np.array(cards[index])) > geometry.TOLERANCE_M:
                raise ValueError("image plane changed")
            loaded = obj.active_material.node_tree.nodes.active.image
            shape = np.load(f"card{index}.npy", mmap_mode="r", allow_pickle=False).shape
            if not loaded.packed_file or tuple(loaded.size) != shape[::-1]:
                raise ValueError("image missing")
            placed_cards.add(index)
            continue
        node = nodes[obj["structure_key"]]
        mesh = obj.data
        coords = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
        mesh.vertices.foreach_get("co", coords)
        world = np.asarray(obj.matrix_world)
        placed = coords.reshape(-1, 3) @ world[:3, :3].T + world[:3, 3]
        indices = np.empty(len(mesh.loops), dtype=np.int32)
        mesh.loops.foreach_get("vertex_index", indices)
        if (
            geometry.largest_offset_m(placed, node.points) > geometry.TOLERANCE_M
            or not np.array_equal(indices, node.triangles.ravel())
            or obj.modifiers
        ):
            raise ValueError("scene geometry changed")
        seen.add(node.key)
    if seen != set(nodes) or placed_cards != set(range(len(cards))):
        raise ValueError("incomplete scene")


def main():
    spec = json.loads(Path("plan.json").read_text())
    plan, projection = spec["studio"], spec["projection"]
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.use_scripts_auto_execute = False
    scene = bpy.context.scene
    scene["notice_en"], scene["notice_es"] = spec["notice"]
    scene["studio"] = json.dumps(plan)
    scene["projection_only"] = projection
    scene["slice_only"] = spec["slice_only"]
    reference = None
    if projection or spec["slice_only"]:
        nodes = {}
        corners = spec["cards"][0]
        reference = reference_axes(corners)
        centre = Vector(np.mean(corners, axis=0))
        span = max((Vector(corners[i]) - Vector(corners[0])).length for i in (1, 3))
    else:
        nodes = geometry.read_glb("model.glb")
        palette = colours()
        for key, node in nodes.items():
            part(node, palette[key], plan)
        low = np.min([n.points.min(axis=0) for n in nodes.values()], axis=0)
        high = np.max([n.points.max(axis=0) for n in nodes.values()], axis=0)
        centre, span = Vector((low + high) / 2), float(max(high - low))
    for index, corners in enumerate(spec["cards"]):
        card(index, corners, projection, reference is not None)
    setup(scene, plan, centre, span, projection, reference)
    path = str(Path("scene.blend").resolve())
    bpy.ops.wm.save_as_mainfile(filepath=path, compress=True)
    bpy.ops.wm.open_mainfile(filepath=path, load_ui=False, use_scripts=False)
    verify(nodes, spec["cards"], plan, reference, span)
    Path("checked").touch()


if __name__ == "__main__":
    main()
