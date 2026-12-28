"""Scoped Blender process. Reads only copied mesh arrays and bounded settings."""

import json
import sys
from pathlib import Path

import bpy  # isort: split

# The standalone bpy wheel registers bmesh on import.
import bmesh
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

print(bpy.app.version_string, flush=True)


def contacts(models):
    trees = {
        k: BVHTree.FromPolygons(v.tolist(), f.tolist(), all_triangles=True)
        for k, (v, f) in models.items()
    }
    result = {}
    for i, key in enumerate(models):
        for other in list(models)[i + 1 :]:
            hits = trees[key].overlap(trees[other])
            if hits:
                result[key + " / " + other] = len(hits)
    return result


def load(name):
    with np.load(name + ".npz", allow_pickle=False) as src:
        return {
            k[:-3]: (src[k].copy(), src[k[:-3] + "__f"].copy()) for k in src if k.endswith("__v")
        }


if sys.argv[1] == "check":
    for label in sys.argv[2:]:
        print(label, contacts(load(label)))
    sys.exit(0)


def relax(v, f, settings):
    mesh = bpy.data.meshes.new("work")
    mesh.from_pydata(v.tolist(), [], f.tolist())
    bm = bmesh.new()
    bm.from_mesh(mesh)
    verts = list(bm.verts)
    for _ in range(settings["relax_passes"]):
        bmesh.ops.smooth_vert(
            bm,
            verts=verts,
            factor=settings["relax_factor"],
            use_axis_x=True,
            use_axis_y=True,
            use_axis_z=True,
        )
    moved = np.array([tuple(x.co) for x in verts])
    bm.free()
    bpy.data.meshes.remove(mesh)
    delta = moved - v
    return (v + delta / np.maximum(1, np.linalg.norm(delta, axis=1)[:, None] / 0.12)).astype("f")


def check_self(vertices, faces):
    tree = BVHTree.FromPolygons(vertices.tolist(), faces.tolist(), all_triangles=True)
    return sum(
        1 for i, j in tree.overlap(tree) if i < j and not set(faces[i]).intersection(faces[j])
    )


def inspect_meshes():
    import hashlib

    parts = load("final")
    report = {
        "intersections": contacts(parts),
        "self": {key: check_self(*pair) for key, pair in parts.items()},
        "digest": hashlib.sha256(Path("final.npz").read_bytes()).hexdigest(),
    }
    Path("inspected.json").write_text(json.dumps(report, indent=2))
    if report["intersections"] or any(report["self"].values()):
        raise ValueError("Blender intersections")
    print("Blender BVH passed", len(parts))


def reopen():
    bpy.ops.wm.open_mainfile(
        filepath=str(Path("columna.blend").resolve()), load_ui=False, use_scripts=False
    )
    parts = load("final")
    objects = {obj.name: obj for obj in bpy.context.scene.objects if obj.type == "MESH"}
    if objects.keys() != parts.keys():
        raise ValueError("Scene part set changed")
    for k, (v, f) in parts.items():
        mesh = objects[k].data
        coords = np.empty(v.size, dtype="f")
        mesh.vertices.foreach_get("co", coords)
        faces = np.empty(f.size, dtype="i")
        mesh.loops.foreach_get("vertex_index", faces)
        if (
            not np.array_equal(faces.reshape(-1, 3), f)
            or np.max(np.abs(coords.reshape(-1, 3) * 1000 - v)) > 0.0001
        ):
            raise ValueError("Scene coordinates changed")
    print("Reopened Blender mesh set", len(parts))


if sys.argv[1] == "inspect":
    inspect_meshes()
    sys.exit(0)

if sys.argv[1] == "reopen":
    reopen()
    sys.exit(0)


def sculpt():
    jobs = json.loads(Path("assemble.json").read_text())["arguments"]
    settings = json.loads(Path("finish.json").read_text())["arguments"]
    if not (1 <= settings["relax_passes"] <= 4 and 0.1 <= settings["relax_factor"] <= 0.4):
        raise ValueError("Unbounded job")
    candidates = {key: load(key) for key in ("native", "fusion", "anchored")}
    choices = {}
    for name in candidates["native"]:
        group = (
            "vertebrae"
            if name.startswith("vertebrae")
            else "discs"
            if name.startswith("intervertebral")
            else "sacrum"
            if name == "sacrum"
            else "spinal"
        )
        choices[name] = jobs[group]
    history = []
    cache = {}
    for _ in range(len(choices) * 2 + 1):
        parts = {}
        for key, recipe in choices.items():
            v, f = candidates[recipe][key]
            if (key, recipe) not in cache:
                cache[key, recipe] = relax(v, f, settings)
            parts[key] = (cache[key, recipe], f)
        conflict = contacts(parts)
        history.append({"recipes": choices.copy(), "contacts": conflict})
        if not conflict:
            break
        for pair in conflict:
            keys = pair.split(" / ")
            # Undo a local step only, first where a soft label meets a bone.
            for candidate in ("anchored", "fusion"):
                eligible = [key for key in keys if choices[key] == candidate]
                if eligible:
                    key = "spinal_canal" if "spinal_canal" in eligible else eligible[0]
                    choices[key] = "fusion" if candidate == "anchored" else "native"
                    break
            else:
                if any(choices[key] != "native" for key in history[-1]["recipes"] if key in keys):
                    continue
                raise ValueError("Contact remains in native geometry")
    if conflict:
        raise ValueError("Cannot resolve contacts")
    checks = {k: check_self(*v) for k, v in parts.items()}
    data = {}
    peak = {}
    for name, (v, f) in parts.items():
        orig = candidates[choices[name]][name][0]
        peak[name] = float(np.linalg.norm(v - orig, axis=1).max())
        data[name + "__v"] = v
        data[name + "__f"] = f
    report = {
        "blender": bpy.app.version_string,
        "trials": history,
        "nonadjacent_self_contacts": checks,
        "max_shift_mm": peak,
    }
    Path("blender.json").write_text(json.dumps(report, indent=2))
    print(report)
    if any(checks.values()):
        raise ValueError("Non-adjacent faces meet")
    np.savez_compressed("sculpted.npz", **data)


if sys.argv[1] == "sculpt":
    sculpt()
    sys.exit(0)


def material(name, color, rough, grain):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*color, 1)
    if not mat.node_tree:
        mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    bs = nodes.get("Principled BSDF")
    bs.inputs["Base Color"].default_value = (*color, 1)
    bs.inputs["Roughness"].default_value = rough
    bs.inputs["Specular IOR Level"].default_value = 0.28
    if grain:
        # Surface finish only, at a uniform scale in metres. No displacement.
        xyz = nodes.new("ShaderNodeTexCoord")
        noise = nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = 1450
        noise.inputs["Detail"].default_value = 2.0
        bump = nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = 0.17
        bump.inputs["Distance"].default_value = 0.00011
        links.new(xyz.outputs["Object"], noise.inputs["Vector"])
        links.new(noise.outputs["Fac"], bump.inputs["Height"])
        links.new(bump.outputs["Normal"], bs.inputs["Normal"])
        xyz.location = (-850, -160)
        noise.location = (-620, -160)
        bump.location = (-290, -160)
    return mat


def make_view(which, view, size, samples):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.unit_settings.system = "METRIC"
    sc.unit_settings.length_unit = "MILLIMETERS"
    sc.render.engine = "CYCLES"
    sc.cycles.samples = samples
    sc.cycles.max_bounces = 4
    sc.cycles.use_denoising = True
    sc.render.threads_mode = "FIXED"
    sc.render.threads = 4
    sc.render.resolution_x = int(0.67 * size)
    sc.render.resolution_y = size
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = "PNG"
    sc.render.film_transparent = True
    sc.render.filepath = str(Path(f"{which}-{view}.png").resolve())
    sc.world = bpy.data.worlds.new("Luz ambiente")
    sc.world.color = (0.16, 0.19, 0.25)
    sc.view_settings.view_transform = "AgX"
    sc.view_settings.look = "AgX - Medium High Contrast"
    sc["Uso"] = "Modelo experimental educativo. Niveles estimados. No usar para diagnóstico."
    sc["Ejes"] = "LPS en metros. El atributo corte mide proximidad a planos sagitales."
    collections = {}
    for key in ("Hueso", "Discos", "Canal y médula", "Estudio"):
        collections[key] = bpy.data.collections.new(key)
        sc.collection.children.link(collections[key])
    mats = {
        "Hueso": material("Marfil", (0.76, 0.61, 0.43), 0.56, True),
        "Discos": material("Fibrocartílago", (0.19, 0.43, 0.48), 0.42, False),
        "Canal y médula": material("Canal", (0.54, 0.28, 0.10), 0.6, False),
    }
    tissue = material("Médula", (0.89, 0.56, 0.19), 0.5, False)
    parts = load(which)
    with np.load(which + ".npz", allow_pickle=False) as data:
        for key, (v, f) in parts.items():
            category = (
                "Discos"
                if key.startswith("intervertebral_")
                else "Canal y médula"
                if key.startswith("spinal")
                else "Hueso"
            )
            geo = bpy.data.meshes.new(key)
            geo.from_pydata((v / 1000).tolist(), [], f.tolist(), shade_flat=False)
            geo.update()
            if geo.validate():
                raise ValueError("Mesh needed repair")
            obj = bpy.data.objects.new(key, geo)
            collections[category].objects.link(obj)
            obj.data.materials.append(tissue if key == "spinal_cord" else mats[category])
            obj["Origen"] = (
                "Reconstrucción experimental. Incluye estimaciones."
                if which == "final"
                else "Referencia"
            )
            obj["Nivel"] = "Estimado"
            attr = geo.attributes.new("corte", "INT", "POINT")
            attr.data.foreach_set("value", data[key + "__s"].astype("i"))
            obj["corte"] = (
                "0 a 0,5 mm o menos del centro sagital · 1 entre planos · 2 fuera de los centros"
            )
    # The canal is a space, not a solid rod. Keep it available on its own layer.
    collections["Canal y médula"].hide_render = True
    collections["Canal y médula"].hide_viewport = True
    ref = load("final")
    cloud = np.concatenate([v for v, _ in ref.values()]) / 1000
    centre = Vector((cloud.max(0) + cloud.min(0)) * 0.5)
    dirs = {
        "three_quarter": (1, -0.78, 0.19),
        "lateral": (1, 0, 0.04),
        "posterior": (0.12, 1, 0.09),
        "detail": (1, 0.56, 0.35),
    }
    axis = Vector(dirs[view]).normalized()
    cam = bpy.data.cameras.new("Cámara ortográfica")
    cam.type = "ORTHO"
    cam.clip_start = 0.005
    cam.clip_end = 5
    obj = bpy.data.objects.new("Cámara", cam)
    collections["Estudio"].objects.link(obj)
    rotation = (-axis).to_track_quat("-Z", "Y")
    up = rotation @ Vector((0, 1, 0))
    right = rotation @ Vector((1, 0, 0))
    x = cloud @ right
    y = cloud @ up
    centre += right * ((max(x) + min(x)) * 0.5 - centre.dot(right))
    centre += up * ((max(y) + min(y)) * 0.5 - centre.dot(up))
    cam.ortho_scale = max(np.ptp(y), np.ptp(x) / 0.67) * 1.12
    if view == "detail":
        focus = ref["vertebrae_L3"][0] / 1000
        centre = Vector((focus.max(0) + focus.min(0)) / 2)
        cam.ortho_scale = max(np.ptp(focus @ up), np.ptp(focus @ right) / 0.67) * 1.18
    obj.location = centre + axis * 0.75
    obj.rotation_euler = rotation.to_euler()
    sc.camera = obj

    def light(name, pos, power, span, tint):
        lamp = bpy.data.lights.new(name, "AREA")
        lamp.energy = power
        lamp.shape = "DISK"
        lamp.size = span
        lamp.color = tint
        ob = bpy.data.objects.new(name, lamp)
        collections["Estudio"].objects.link(ob)
        ob.location = centre + right * pos[0] + up * pos[1] + axis * pos[2]
        ob.rotation_euler = (centre - ob.location).to_track_quat("-Z", "Y").to_euler()

    light("Principal", (-0.29, 0.31, 0.29), 3.5, 0.23, (1.0, 0.93, 0.81))
    light("Relleno", (0.26, -0.05, 0.3), 0.78, 0.27, (0.70, 0.84, 1.0))
    light("Perfil", (0.16, 0.13, -0.22), 2.75, 0.23, (0.81, 0.91, 1.0))
    for area in bpy.context.screen.areas if bpy.context.screen else []:
        if area.type == "VIEW_3D":
            space = area.spaces.active
            space.overlay.show_overlays = False
            space.shading.color_type = "MATERIAL"
            space.clip_start = 0.001
            space.region_3d.view_location = centre
            space.region_3d.view_distance = cam.ortho_scale * 1.2
            space.region_3d.view_rotation = rotation
            space.region_3d.view_perspective = "ORTHO"
    bpy.context.view_layer.update()
    if (
        which == "final"
        and view == json.loads(Path("finish.json").read_text())["arguments"]["view"]
    ):
        bpy.context.preferences.filepaths.save_version = 0
        bpy.ops.wm.save_as_mainfile(filepath=str(Path("columna.blend").resolve()), compress=True)
    bpy.ops.render.render(write_still=True)


if sys.argv[1] == "render":
    for item in sys.argv[4:]:
        model, view = item.split("-")
        make_view(model, view, int(sys.argv[2]), int(sys.argv[3]))
