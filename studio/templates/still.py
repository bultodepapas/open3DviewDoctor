# SPDX-License-Identifier: GPL-3.0-or-later
"""Orthographic stills of a verified GLB, from named anatomical directions.

Run by Blender as a subprocess:
    blender -b --offline-mode --factory-startup --python-exit-code 1 -P still.py -- job.json

The script reads one job description, checks it, and writes PNG files into the
job's out_dir. It moves no vertex: the meshes are shown as imported, and the job fails if
their hash after the last render differs from the one at import.

Coordinates. The GLB uses glTF axes: +X patient's left, +Y head, +Z front. Blender's
importer turns that into Blender axes: +X patient's left, +Z head, -Y front.
"""

import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from kit.scene import GeometryLock

VIEWS = {
    # name: (direction from the centre to the camera, up vector), in Blender axes
    "anterior": (Vector((0, -1, 0)), Vector((0, 0, 1))),
    "posterior": (Vector((0, 1, 0)), Vector((0, 0, 1))),
    "left": (Vector((1, 0, 0)), Vector((0, 0, 1))),
    "right": (Vector((-1, 0, 0)), Vector((0, 0, 1))),
    "superior": (Vector((0, 0, 1)), Vector((0, 1, 0))),
    "inferior": (Vector((0, 0, -1)), Vector((0, -1, 0))),
}
PATIENT_LEFT = Vector((1, 0, 0))
ALLOWED = {"template", "version", "model", "out_dir", "views", "width", "height", "samples", "hide"}


def fail(message):
    print(f"still.py: {message}", file=sys.stderr)
    sys.exit(1)


def read_job():
    args = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    if len(args) != 1:
        fail("expected exactly one argument: the job description")
    job = json.loads(Path(args[0]).read_text(encoding="utf-8"))
    if not isinstance(job, dict) or set(job) - ALLOWED:
        fail(f"unknown fields: {sorted(set(job) - ALLOWED)}")
    if job.get("template") != "still" or job.get("version") != 1:
        fail("this script runs template 'still', version 1")
    model, out_dir = Path(job.get("model", "")), Path(job.get("out_dir", ""))
    if not model.is_absolute() or not out_dir.is_absolute():
        fail("model and out_dir must be absolute paths")
    if model.suffix != ".glb" or not model.is_file():
        fail("model must be an existing .glb file")
    views = job.get("views", ["anterior"])
    if not isinstance(views, list) or not views or any(v not in VIEWS for v in views):
        fail(f"views must be a list from {sorted(VIEWS)}")
    width, height, samples = job.get("width", 1600), job.get("height", 1600), job.get("samples", 64)
    for name, value, low, high in (("width", width, 64, 4096), ("height", height, 64, 4096), ("samples", samples, 1, 1024)):
        if not isinstance(value, int) or not low <= value <= high:
            fail(f"{name} must be an integer from {low} to {high}")
    hide = job.get("hide", [])
    if not isinstance(hide, list) or any(not isinstance(k, str) for k in hide):
        fail("hide must be a list of structure keys")
    return model, out_dir, views, width, height, samples, set(hide)


def bounds(objects):
    corners = [o.matrix_world @ Vector(c) for o in objects for c in o.bound_box]
    low = Vector(tuple(min(c[i] for c in corners) for i in range(3)))
    high = Vector(tuple(max(c[i] for c in corners) for i in range(3)))
    return low, high


def flat_material(name, colour):
    material = bpy.data.materials.new(name)
    material.use_nodes = True
    nodes = material.node_tree.nodes
    nodes.clear()
    emission = nodes.new("ShaderNodeEmission")
    emission.inputs["Color"].default_value = (*colour, 1.0)
    output = nodes.new("ShaderNodeOutputMaterial")
    material.node_tree.links.new(emission.outputs["Emission"], output.inputs["Surface"])
    return material


def add_text(body, location, size, rotation, material):
    curve = bpy.data.curves.new(f"text-{body}", type="FONT")
    curve.body, curve.size, curve.align_x, curve.align_y = body, size, "CENTER", "CENTER"
    obj = bpy.data.objects.new(f"text-{body}", curve)
    obj.location, obj.rotation_euler = location, rotation
    obj.data.materials.append(material)
    bpy.context.collection.objects.link(obj)
    return obj


def add_bar(start, end, thickness, toward_camera, material):
    """A thin box from start to end: the scale bar."""
    mesh = bpy.data.meshes.new("scale-bar")
    axis = (end - start).normalized()
    side = axis.cross(toward_camera).normalized() * thickness / 2
    depth = toward_camera.normalized() * thickness / 2
    points = [start + a * side + b * depth for a in (-1, 1) for b in (-1, 1)]
    points += [end + a * side + b * depth for a in (-1, 1) for b in (-1, 1)]
    faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    mesh.from_pydata([tuple(p) for p in points], [], faces)
    obj = bpy.data.objects.new("scale-bar", mesh)
    obj.data.materials.append(material)
    bpy.context.collection.objects.link(obj)
    return obj


def use_gpu(scene):
    scene.cycles.device = "CPU"
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        for kind in ("OPTIX", "CUDA", "METAL"):
            try:
                prefs.compute_device_type = kind
            except TypeError:
                continue
            prefs.get_devices()
            chosen = [d for d in prefs.devices if d.type == kind]
            if chosen:
                for d in prefs.devices:
                    d.use = d.type == kind
                scene.cycles.device = "GPU"
                return kind
    except Exception as error:  # noqa: BLE001 - a render on the CPU is still a correct render
        print(f"still.py: GPU not used ({error})")
    return "CPU"


def main():
    model, out_dir, views, width, height, samples, hide = read_job()
    out_dir.mkdir(parents=True, exist_ok=True)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(model))
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    if not meshes:
        fail("the model holds no mesh")
    lock = GeometryLock(model)
    for obj in meshes:
        if obj.name in hide:
            obj.hide_render = True
    shown = [o for o in meshes if not o.hide_render]
    if not shown:
        fail("every structure is hidden")
    low, high = bounds(shown)
    centre, size = (low + high) / 2, high - low
    radius = size.length / 2

    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    device = use_gpu(scene)
    scene.cycles.samples = samples
    scene.render.resolution_x, scene.render.resolution_y = width, height
    scene.render.image_settings.file_format = "PNG"
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"

    world = bpy.data.worlds.new("world")
    world.use_nodes = True
    background = world.node_tree.nodes["Background"]
    background.inputs["Color"].default_value = (0.93, 0.93, 0.93, 1.0)
    background.inputs["Strength"].default_value = 0.9
    scene.world = world

    camera_data = bpy.data.cameras.new("camera")
    camera_data.type = "ORTHO"
    camera = bpy.data.objects.new("camera", camera_data)
    scene.collection.objects.link(camera)
    scene.camera = camera
    sun_data = bpy.data.lights.new("sun", type="SUN")
    sun_data.energy, sun_data.angle = 2.5, math.radians(25)
    sun = bpy.data.objects.new("sun", sun_data)
    scene.collection.objects.link(sun)
    ink = flat_material("ink", (0.05, 0.05, 0.05))

    written = []
    for view in views:
        toward, up = VIEWS[view]
        right = up.cross(toward).normalized()  # the picture's right-hand direction
        camera.location = centre + toward * (radius * 4 + 1.0)
        camera.rotation_euler = _look(toward, up)
        extent_x = max(abs(size.dot(Vector((abs(right.x), abs(right.y), abs(right.z))))), 1e-6)
        extent_y = max(abs(size.dot(Vector((abs(up.x), abs(up.y), abs(up.z))))), 1e-6)
        aspect = width / height
        camera_data.ortho_scale = 1.35 * max(extent_x, extent_y * aspect)
        camera_data.clip_start, camera_data.clip_end = 0.01, radius * 10 + 10
        sun.rotation_euler = _look((toward + up * 0.6 + right * 0.4).normalized(), up)

        extras = []
        half_w = camera_data.ortho_scale / 2
        half_h = half_w / aspect
        front = centre + toward * (radius * 1.5)
        rotation = _look(toward, up)
        letter = 0.07 * camera_data.ortho_scale
        # Side letters: where the patient's left falls in this picture comes from the
        # coordinates, not from the view's name.
        lateral = PATIENT_LEFT.dot(right)
        if abs(lateral) > 0.5:
            sign = 1 if lateral > 0 else -1
            extras.append(add_text("L", front + right * sign * half_w * 0.88 + up * half_h * 0.85, letter, rotation, ink))
            extras.append(add_text("R", front - right * sign * half_w * 0.88 + up * half_h * 0.85, letter, rotation, ink))
        # Scale bar: 50 mm, or 10 mm for a small model. Blender units are metres.
        bar_m = 0.05 if camera_data.ortho_scale > 0.12 else 0.01
        start = front - right * half_w * 0.9 - up * half_h * 0.88
        extras.append(add_bar(start, start + right * bar_m, 0.006 * camera_data.ortho_scale, toward, ink))
        extras.append(
            add_text(f"{int(bar_m * 1000)} mm", start + right * bar_m / 2 + up * letter * 0.6, letter * 0.5, rotation, ink)
        )

        target = out_dir / f"{view}.png"
        scene.render.filepath = str(target)
        bpy.ops.render.render(write_still=True)
        written.append(target.name)
        for obj in extras:
            bpy.data.objects.remove(obj, do_unlink=True)

    record = {
        "template": "still",
        "version": 1,
        "blender": bpy.app.version_string,
        "device": device,
        "views": written,
        "structures_shown": sorted(o.name for o in shown),
        "geometry": lock.check(),
        "note": "Orthographic. Side letters and scale bar computed from the model's coordinates.",
    }
    (out_dir / "render.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print("still.py: wrote", ", ".join(written))


def _look(toward, up):
    """Euler rotation of an object whose -Z axis looks back along ``toward`` with ``up`` as +Y."""
    from mathutils import Matrix

    z = toward.normalized()
    x = up.cross(z).normalized()
    y = z.cross(x).normalized()
    return Matrix((x, y, z)).transposed().to_euler()


main()
