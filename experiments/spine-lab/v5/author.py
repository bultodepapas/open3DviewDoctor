"""Add reversible V4 comparison and slice-local evidence to a checked Blender scene."""

import hashlib
import json
import re
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

BLEND = Path("anatomia.blend").resolve()
CONTROL = "Volver a V4"
SIGNAL = "Marcas de señal"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def checked(name):
    path = Path(name)
    if digest(path) != Path(str(path) + ".sha256").read_text().strip():
        raise ValueError("Changed input")
    return path.resolve()


def driver(ob, prop, fields, expr):
    curve = ob.driver_add(prop).driver
    curve.type = "SCRIPTED"
    for name, field in fields.items():
        var = curve.variables.new()
        var.name = name
        var.type = "SINGLE_PROP"
        target = var.targets[0]
        target.id_type = "SCENE"
        target.id = bpy.context.scene
        target.data_path = '["' + field + '"]'
    curve.expression = expr
    if not curve.is_simple_expression:
        raise ValueError("Scripted expression not permitted")


def add_markers(planes, signals):
    folder = bpy.data.collections.new("RM · Contraste puntual")
    bpy.context.scene.collection.children.link(folder)
    material = bpy.data.materials.new("Señal en T2")
    material.diffuse_color = (0.14, 1, 0.75, 1)
    counts = {}
    for index, plane in planes.items():
        matches = re.fullmatch(r"RM \d+ · Axial T2 · (\d+) · (\d+)", plane.name)
        if not matches:
            continue
        group, k = matches.groups()
        report = signals["series"]["ax" + group]
        points = report["slices"][int(k) - 1]["points"]
        if not points:
            continue
        counts[index] = len(points)
        w, h = report["shape"][:2]
        corners = np.array([v.co[:] for v in plane.data.vertices])
        u, v = (corners[1] - corners[0]) / w, (corners[3] - corners[0]) / h
        if not np.allclose(
            np.linalg.norm([u, v], axis=1) * 1000, report["spacing"][:2], atol=0.0001
        ):
            raise ValueError("Inconsistent card geometry")
        geo = bpy.data.curves.new(f"Señales · {index:02}", "CURVE")
        geo.dimensions = "3D"
        geo.bevel_depth = 0.000065
        geo.bevel_resolution = 1
        geo.materials.append(material)
        ob = bpy.data.objects.new(geo.name, geo)
        ob["Solo plano"] = index
        ob["Origen"] = "Focos oscuros de T2 con repetición espacial. Identidad desconocida."
        ob.hide_render = True
        ob.hide_select = True
        ob.show_in_front = True
        folder.objects.link(ob)
        driver(
            ob,
            "hide_viewport",
            {"corte": "Corte RM", "activo": SIGNAL},
            f"corte != {index} or activo == 0",
        )
        for point in points:
            center = corners[0] + (point["x"] + 0.5) * u + (point["y"] + 0.5) * v
            line = geo.splines.new("POLY")
            line.points.add(23)
            line.use_cyclic_u = True
            for pt, t in zip(line.points, np.arange(24) * (np.pi / 12), strict=True):
                pos = center + 0.00095 * (
                    np.cos(t) * u / np.linalg.norm(u) + np.sin(t) * v / np.linalg.norm(v)
                )
                pt.co = (*pos, 1)
    if sum(counts.values()) != sum(
        item.get("counts", {}).get("confirmed", 0) for item in signals["series"].values()
    ):
        raise ValueError("Missing axial planes")
    return counts


def changed(sc):
    sc.update_tag()
    bpy.context.view_layer.update()


def reopen():
    bpy.ops.wm.open_mainfile(filepath=str(checked(BLEND)), load_ui=True, use_scripts=False)
    return bpy.context.scene


def run():
    report = json.loads(Path("reopened.json").read_text())
    if report["hash"] != digest(BLEND):
        raise ValueError("Unexpected layered scene")
    signals = json.loads(checked("roots.json").read_text())
    if digest(checked("final.npz")) != signals["inputs"]["final.npz"]:
        raise ValueError("Evidence/model mismatch")
    sc = reopen()
    if CONTROL in sc:
        raise ValueError("Already processed")
    sc[CONTROL] = 0.0
    sc.id_properties_ui(CONTROL).update(
        min=0.0,
        max=1.0,
        description="0 muestra V5. 1 muestra V4. Valores intermedios solo para comparación",
    )
    sc[SIGNAL] = False
    sc.id_properties_ui(SIGNAL).update(
        description="Anillos únicamente en su plano axial. No representan nervios"
    )
    sc["Ejes"] = "LPS en metros. Movimiento V5 en milímetros"
    planes = {int(ob["Plano"]): ob for ob in sc.objects if "Plano" in ob}
    counts = add_markers(planes, signals)
    meshes = {}
    with (
        np.load(checked("combined.npz"), allow_pickle=False) as v5,
        np.load(checked("layers4.npz"), allow_pickle=False) as v4,
    ):
        for key in v5.files:
            if not key.endswith("__v"):
                continue
            ob = sc.objects[key[:-3]]
            a, b = v5[key], v4[key]
            meshes[ob.name] = (a, b)
            if not np.array_equal(v4[ob.name + "__f"], v5[ob.name + "__f"]):
                raise ValueError("Topology changed")
            if np.array_equal(a, b):
                continue
            ob.shape_key_add(name="V5", from_mix=False)
            target = ob.shape_key_add(name="V4", from_mix=False)
            target.data.foreach_set("co", np.ascontiguousarray(b / 1000, dtype="f").ravel())
            driver(target, "value", {"previo": CONTROL}, "previo")
            dist = np.linalg.norm(a - b, axis=1).astype("f")
            attr = ob.data.attributes.new("movimiento_v5_mm", "FLOAT", "POINT")
            attr.data.foreach_set("value", dist)
            ob["Cambio máximo (mm)"] = float(dist.max())
    guide = bpy.data.texts["LEEME · V4"]
    guide.name = "LEEME · V5"
    guide.clear()
    guide.write("""V5 · MODELO PRIVADO · Uso experimental. Los niveles están estimados.
En Propiedades de escena → Propiedades personalizadas
• Volver a V4. 0 muestra la V5. 1 recupera las posiciones anteriores.
• Corte RM. 0 oculta las imágenes. Para cada número consulta la lista de abajo.
• Marcas de señal. Anillos de referencia de tamaño fijo en el plano axial activo.
  Los anillos no representan tamaños, raíces nerviosas ni trayectorias.
  Pueden corresponder a otras estructuras o a artefactos. Desactívalos para ver la señal original.
Las imágenes privadas de 8 bits están incrustadas. Usa vista sólida con color Textura.
El atributo movimiento_v5_mm mide cambios entre modelos. No estima error anatómico.
El canal representa un espacio. Activa Canal y médula por separado.
Músculos y vasos parciales heredados de V4. No se modelan hallazgos clínicos.

""")
    for i, ob in sorted(planes.items()):
        guide.write(ob.name + (f"   ·   {counts[i]} marcas" if i in counts else "") + "\n")
    bpy.context.preferences.filepaths.save_version = 0
    changed(sc)
    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND), compress=True)
    Path(str(BLEND) + ".sha256").write_text(digest(BLEND) + "\n")
    sc = reopen()
    # Blender omits hidden geometry from the evaluated graph. Change visibility only in memory.
    for collection in bpy.data.collections:
        collection.hide_viewport = False
    worst = 0.0
    for t in (0.0, 1.0, 0.5):
        sc[CONTROL] = t
        changed(sc)
        trees = {}
        dg = bpy.context.evaluated_depsgraph_get()
        for key, (a, b) in meshes.items():
            obj = sc.objects[key].evaluated_get(dg)
            coords = np.empty_like(a)
            obj.data.vertices.foreach_get("co", coords.ravel())
            faces = np.empty((len(obj.data.polygons), 3), "i")
            obj.data.loops.foreach_get("vertex_index", faces.ravel())
            tree = BVHTree.FromPolygons(
                (coords * 1000).tolist(), faces.tolist(), all_triangles=True
            )
            if any(
                i < j and not set(faces[i]).intersection(faces[j]) for i, j in tree.overlap(tree)
            ):
                raise ValueError("Self collision " + key)
            if any(tree.overlap(other) for other in trees.values()):
                raise ValueError("Contact " + key)
            trees[key] = tree
            worst = max(
                worst, float(np.max(np.linalg.norm(coords * 1000 - ((1 - t) * a + t * b), axis=1)))
            )
        print("Verified", t, worst, flush=True)
    if worst > 0.0001:
        raise ValueError(f"Incorrect motion {worst}")
    sc[CONTROL] = 0.0
    if any(ob.visible_get() for ob in sc.objects if "Solo plano" in ob):
        raise ValueError("Markers always visible")
    sc[SIGNAL] = True
    for k in range(len(planes) + 1):
        sc["Corte RM"] = k
        changed(sc)
        if [x["Plano"] for x in sc.objects if "Plano" in x and x.visible_get()] != (
            [k] if k else []
        ):
            raise ValueError("Wrong plane")
        if [x["Solo plano"] for x in sc.objects if "Solo plano" in x and x.visible_get()] != (
            [k] if k in counts else []
        ):
            raise ValueError("Wrong markers")
    sc[SIGNAL] = False
    sc["Corte RM"] = 0
    changed(sc)
    report.update(worst_mm=worst, hash=digest(BLEND), markers=counts)
    Path("reopened.json").write_text(json.dumps(report, indent=2))
    print(report)
    # Frame the two caudal discs together. This last camera is for the PNG only.
    for key in meshes:
        if key.startswith("ax") or key in ("aorta", "inferior_vena_cava"):
            sc.objects[key].hide_render = True
    levels = sorted(k for k in meshes if k.startswith("intervertebral_disc_L"))[-2:]
    if len(levels) == 2:
        focus = np.concatenate([meshes[k][0] for k in levels]) / 1000
        centre = Vector((focus.min(0) + focus.max(0)) / 2)
        axis = Vector((1.0, -0.43, 0.18)).normalized()
        cam = sc.camera
        cam.location = centre + axis * 0.75
        cam.rotation_euler = (-axis).to_track_quat("-Z", "Y").to_euler()
        cam.data.ortho_scale = 0.092
        sc.render.resolution_x = 1200
        sc.render.resolution_y = 930
        sc.cycles.samples = 20
        sc.render.filepath = "//detalle.png"
        bpy.ops.render.render(write_still=True)


run()
