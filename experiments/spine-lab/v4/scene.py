"""Assemble verified fixed spine, discrete muscle regions and optional context in Blender."""

import hashlib
import json
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def trusted(path):
    if digest(path) != Path(str(path) + ".sha256").read_text().strip():
        raise ValueError("Changed input")
    return str(path.resolve())


def inspect(parts):
    trees = {}
    self_contact = {}
    hits = {}
    for key, (v, f) in parts.items():
        tree = BVHTree.FromPolygons(v.tolist(), f.tolist(), all_triangles=True)
        trees[key] = tree
        self_contact[key] = sum(
            1 for a, b in tree.overlap(tree) if a < b and not set(f[a]).intersection(f[b])
        )
    for a, x in trees.items():
        for b, y in trees.items():
            if a < b and (overlap := x.overlap(y)):
                hits[a + " / " + b] = len(overlap)
    report = {
        "intersections": hits,
        "self_contacts": self_contact,
        "digest": digest(Path("combined.npz")),
    }
    Path("inspection_all.json").write_text(json.dumps(report, indent=2))
    if hits or any(self_contact.values()):
        print(hits, self_contact)
        raise ValueError("Conflict")
    print("BVH passed", len(parts))


def material(name, color):
    m = bpy.data.materials.new(name)
    m.diffuse_color = (*color, 1.0)
    if bpy.app.version < (5, 0, 0):
        m.use_nodes = True
    node = m.node_tree.nodes.get("Principled BSDF")
    node.inputs["Base Color"].default_value = (*color, 1.0)
    node.inputs["Roughness"].default_value = 0.56
    return m


def open_scene(path):
    bpy.ops.wm.open_mainfile(filepath=trusted(path), load_ui=True, use_scripts=False)
    return bpy.context.scene


def build(parts):
    sc = open_scene(Path("desk.blend"))
    del sc["Ajuste V3"]
    sc["Corte RM"] = 0
    for text in list(bpy.data.texts):
        if text.name.startswith("LEEME"):
            bpy.data.texts.remove(text)
    bpy.data.texts.new("LEEME · V4").write("""V4  ·  MODELO POR CAPAS  ·  PRIVADO
Propiedades de escena → Propiedades personalizadas → Corte RM
0 oculta las imágenes. Elige un plano y gira la vista. Usa vista sólida con color Textura.
Las imágenes de 8 bits están incrustadas. Su registro puede contener errores.
Los músculos son regiones de acuerdo entre predicciones T1 y T2.
Los cortes y los cierres de los extremos limitan el modelo. No rellenamos las separaciones.
Los vasos provienen de una sola segmentación sagital y son aproximaciones parciales.
Activa Canal y médula por separado. El canal corresponde a un espacio.
No se han generado raíces individuales, hernias ni contactos patológicos.
Uso educativo. Las piezas y los niveles son estimados.
""")
    if any(k.startswith(("autochthon_", "iliopsoas_")) for k in parts):
        guide = bpy.data.texts["LEEME · V4"]
        guide.clear()
        guide.write(
            "V4 · Cobertura sagital parcial. Uso educativo.\nLos músculos están recortados al campo y no separan sus componentes.\nLos vasos proceden de la misma segmentación estimada.\nUsa Corte RM en propiedades de escena. 0 oculta las imágenes privadas.\nNo se han modelado raíces ni establecido hallazgos clínicos."
        )
    for obj in list(sc.objects):
        if obj.type == "MESH" and "Plano" not in obj:
            if obj.name not in parts:
                raise ValueError("Mismatched desk")
            key = obj.name
            v, f = parts[key]
            obj.shape_key_clear()
            obj.data.vertices.foreach_set("co", np.ascontiguousarray(v / 1000, dtype="f").ravel())
            obj.vertex_groups.clear()
            for name in ["delta_mm", "densidad_perfiles", "corte"]:
                attr = obj.data.attributes.get(name)
                if attr is not None:
                    obj.data.attributes.remove(attr)
            if "corte" in obj:
                del obj["corte"]
            obj.data.update()
    collections = {}
    colors = {
        "510": (0.42, 0.065, 0.043),
        "511": (0.29, 0.033, 0.024),
        "512": (0.49, 0.10, 0.068),
        "513": (0.36, 0.066, 0.052),
        "aorta": (0.47, 0.022, 0.021),
        "inferior_vena_cava": (0.025, 0.133, 0.23),
    }
    labels = {
        "510": "Multífido",
        "511": "Erector de la columna",
        "512": "Psoas mayor",
        "513": "Cuadrado lumbar",
        "aorta": "Aorta",
        "inferior_vena_cava": "Vena cava inferior",
    }
    for category in ("autochthon", "iliopsoas"):
        for side in ("left", "right"):
            name = category + "_" + side
            colors[name] = (
                (0.32, 0.055, 0.041) if category == "autochthon" else (0.43, 0.086, 0.063)
            )
            labels[name] = ("Paravertebral" if category == "autochthon" else "Iliopsoas") + (
                " izq." if side == "left" else " der."
            )
    mats = {k: material(labels[k], v) for k, v in colors.items()}
    for key, (v, f) in parts.items():
        if key in sc.objects:
            continue
        muscle = key.startswith("ax")
        code = key.split("_")[-1][:3] if muscle else key
        title = "Músculos · grupo " + key[2 : key.index("_")] if muscle else "Vasos · parciales"
        if key.startswith(("autochthon_", "iliopsoas_")):
            title = "Grupos musculares · sagital"
        if title not in collections:
            col = bpy.data.collections.new(title)
            sc.collection.children.link(col)
            collections[title] = col
        mesh = bpy.data.meshes.new(key)
        mesh.from_pydata((v / 1000).tolist(), [], f.tolist(), shade_flat=False)
        mesh.update()
        if mesh.validate():
            raise ValueError("Invalid partial structure")
        obj = bpy.data.objects.new(key, mesh)
        collections[title].objects.link(obj)
        mesh.materials.append(mats[code])
        obj["Estructura"] = labels[code] + (
            " · " + ("izq." if key[-1] == "1" else "der.") if muscle else ""
        )
        obj["Origen"] = (
            "Consenso parcial T1 y T2 · MuscleMap"
            if muscle
            else "Capa sagital parcial · TotalSegmentator"
        )
        obj["Nivel"] = "Estimado. Extremos inferidos."
    sc.update_tag()
    bpy.context.view_layer.update()
    # Frame according to the full model instead of sampling the first stack.
    cloud = np.vstack([p[0] for p in parts.values()]) / 1000
    centre = Vector((cloud.min(0) + cloud.max(0)) / 2)
    cam = sc.camera
    rotation = cam.matrix_world.to_quaternion()
    cam.location = centre + (rotation @ Vector((0, 0, 0.75)))
    cam.data.ortho_scale = 1.13 * max(
        np.ptp(cloud @ np.array(rotation @ Vector((1, 0, 0)))) / 0.88,
        np.ptp(cloud @ np.array(rotation @ Vector((0, 1, 0)))),
    )
    sc.render.resolution_x = 1144
    sc.render.resolution_y = 1300
    sc.render.resolution_percentage = 100
    sc.cycles.samples = 14
    sc.render.filepath = "//capas.png"
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                region = area.spaces.active.region_3d
                region.view_location = centre
                region.view_distance = cam.data.ortho_scale * 1.28
                region.view_rotation = rotation
    bpy.context.preferences.filepaths.save_version = 0
    bpy.context.view_layer.update()
    dest = Path("anatomia.blend").resolve()
    bpy.ops.wm.save_as_mainfile(filepath=str(dest), compress=True)
    Path(str(dest) + ".sha256").write_text(digest(dest) + "\n")
    return dest


def verify(path, parts):
    sc = open_scene(path)
    objects = {o.name: o for o in sc.objects if o.type == "MESH" and "Plano" not in o}
    if objects.keys() != parts.keys():
        raise ValueError("Part set changed")
    maximum = 0.0
    for k, ob in objects.items():
        orig, f = parts[k]
        v = np.empty(orig.shape, "f")
        indices = np.empty(f.shape, "i")
        ob.data.vertices.foreach_get("co", v.ravel())
        ob.data.loops.foreach_get("vertex_index", indices.ravel())
        if (
            ob.data.shape_keys
            or not np.allclose(np.array(ob.matrix_world), np.eye(4))
            or not np.array_equal(indices, f)
        ):
            raise ValueError("Invalid scene geometry")
        maximum = max(maximum, float(np.linalg.norm(v * 1000 - orig, axis=1).max()))
    if maximum > 0.0001:
        raise ValueError("Misplaced mesh")
    planes = [o for o in sc.objects if "Plano" in o]
    for i in range(len(planes) + 1):
        sc["Corte RM"] = i
        sc.update_tag()
        bpy.context.view_layer.update()
        visible = [int(o["Plano"]) for o in planes if o.visible_get()]
        if visible != ([i] if i else []):
            raise ValueError("Wrong plane")
    sc["Corte RM"] = 0
    sc.update_tag()
    bpy.context.view_layer.update()
    report = {
        "parts": len(objects),
        "planes": len(planes),
        "worst_mm": maximum,
        "hash": digest(path),
    }
    Path("reopened.json").write_text(json.dumps(report, indent=2))
    print(report)
    bpy.ops.render.render(write_still=True)


with np.load(trusted(Path("combined.npz")), allow_pickle=False) as z:
    parts = {k[:-3]: (z[k], z[k[:-3] + "__f"]) for k in z if k.endswith("__v")}
inspect(parts)
verify(build(parts), parts)
