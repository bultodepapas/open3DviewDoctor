"""Add a reversible, common, non-scripted V2 to V3 control. Run in scoped bpy only."""

import hashlib
import json
from pathlib import Path

import bpy
import numpy as np
from mathutils.bvhtree import BVHTree

CONTROL = "Ajuste V3"
DEST = Path("columna-editable.blend").resolve()
GUIDE = """MODELO DE ESTUDIO  /  V3

Propiedades de escena → Propiedades personalizadas → Ajuste V3
0 reproduce V2. 1 muestra V3. Todas las piezas comparten el mismo control.
El valor intermedio interpola las dos mallas. No representa un movimiento de la columna.

Para un ensayo local, duplica el archivo, selecciona una pieza y crea una
clave de forma desde la mezcla actual. Para limitar el efecto de la segunda
clave, asígnale un grupo de vértices. Las zonas de transición también se mueven.

«Cambio V3» contiene pesos proporcionales al desplazamiento.
«Apoyo local» indica densidad relativa de perfiles ponderados de la rejilla.
«delta_mm» contiene la magnitud sin normalizar del ajuste entre versiones.
«corte» describe la proximidad de V3 a un plano sagital, incluso al mover el control.
No son medidas de certeza. Los niveles y las superficies son estimaciones.
La colección Canal y médula se muestra por separado. Los cortes se revisan en cortes.html.

Uso educativo. Evita tomar decisiones clínicas con el modelo.
"""


def load(name):
    path = Path(name + ".npz")
    if (
        hashlib.sha256(path.read_bytes()).hexdigest()
        != Path(str(path) + ".sha256").read_text().strip()
    ):
        raise ValueError("Input changed")
    with np.load(path, allow_pickle=False) as z:
        return dict(z)


def scene(path):
    bpy.ops.wm.open_mainfile(filepath=str(path.resolve()), load_ui=True, use_scripts=False)
    return bpy.context.scene


def meshes(sc):
    return {obj.name: obj for obj in sc.objects if obj.type == "MESH"}


def mask(ob, title, values, limit):
    group = ob.vertex_groups.new(name=title)
    weights = np.rint(100 * np.minimum(values / max(limit, 1e-8), 1)).astype(int)
    for weight in np.unique(weights):
        if weight:
            group.add(np.flatnonzero(weights == weight).tolist(), float(weight / 100), "REPLACE")


def create(old, new, density):
    sc = scene(Path("columna.blend"))
    sc[CONTROL] = 1.0
    sc.id_properties_ui(CONTROL).update(
        min=0.0,
        max=1.0,
        soft_min=0.0,
        soft_max=1.0,
        description="0 recupera V2 y 1 aplica todo el ajuste V3",
    )
    bpy.data.texts.new("LEEME · V3").write(GUIDE)
    peak = np.percentile(np.concatenate(list(density.values())), 95)
    scale = max(np.linalg.norm(new[k] - old[k], axis=1).max() for k in old if k.endswith("__v"))
    for k, ob in meshes(sc).items():
        if not np.array_equal(old[k + "__f"], new[k + "__f"]):
            raise ValueError("Different topology")
        v, w = old[k + "__v"], new[k + "__v"]
        delta = np.linalg.norm(w - v, axis=1)
        ob.data.vertices.foreach_set("co", np.ascontiguousarray(v / 1000, dtype="f").ravel())
        ob.shape_key_add(name="V2 · Base", from_mix=False)
        key = ob.shape_key_add(name="V3 · Ajuste", from_mix=False)
        key.data.foreach_set("co", np.ascontiguousarray(w / 1000, dtype="f").ravel())
        key.value = 1.0
        driver = key.driver_add("value").driver
        driver.type = "AVERAGE"
        var = driver.variables.new()
        var.type = "SINGLE_PROP"
        src = var.targets[0]
        src.id_type = "SCENE"
        src.id = sc
        src.data_path = '["' + CONTROL + '"]'
        mask(ob, "Apoyo local", density[k], peak)
        mask(ob, "Cambio V3", delta, scale)
        for label, values in [("delta_mm", delta), ("densidad_perfiles", density[k])]:
            attr = ob.data.attributes.new(label, "FLOAT", "POINT")
            attr.data.foreach_set("value", np.ascontiguousarray(values, dtype="f"))
        ob.data.update()
    cloud = np.vstack([array for name, array in new.items() if name.endswith("__v")]) / 1000.0
    centre = 0.5 * (cloud.min(axis=0) + cloud.max(axis=0))
    for s in bpy.data.screens:
        for area in s.areas:
            if area.type == "VIEW_3D":
                space = area.spaces.active
                space.overlay.show_overlays = False
                space.shading.type = "SOLID"
                space.shading.color_type = "MATERIAL"
                space.clip_start = 0.001
                space.region_3d.view_location = centre
                space.region_3d.view_distance = sc.camera.data.ortho_scale * 1.25
                space.region_3d.view_rotation = sc.camera.matrix_world.to_quaternion()
                space.region_3d.view_perspective = "ORTHO"
            if area.type == "PROPERTIES":
                area.spaces.active.context = "SCENE"
    bpy.context.preferences.filepaths.save_version = 0
    bpy.context.view_layer.update()
    bpy.ops.wm.save_as_mainfile(filepath=str(DEST), compress=True)


def verify(old, new):
    sc = scene(DEST)
    views = [a.spaces.active for a in bpy.context.screen.areas if a.type == "VIEW_3D"]
    if not views or any(
        abs(view.region_3d.view_distance - sc.camera.data.ortho_scale * 1.25) > 0.00001
        for view in views
    ):
        raise ValueError("Saved viewport framing")
    for collection in bpy.data.collections:
        collection.hide_viewport = False
    objs = meshes(sc)
    if set(objs) != {k[:-3] for k in new if k.endswith("__v")}:
        raise ValueError("Part set")
    report = {}
    for t in [0.0, 0.5, 1.0]:
        sc[CONTROL] = t
        sc.update_tag()
        bpy.context.view_layer.update()
        deps = bpy.context.evaluated_depsgraph_get()
        trees = {}
        errors = []
        for k, ob in objs.items():
            mesh = ob.evaluated_get(deps).data
            pts = np.empty((len(mesh.vertices), 3), "f")
            mesh.vertices.foreach_get("co", pts.ravel())
            pts *= 1000
            expected = (1 - t) * old[k + "__v"].astype(float) + t * new[k + "__v"].astype(float)
            errors.append(float(np.linalg.norm(pts - expected, axis=1).max()))
            faces = np.empty(len(mesh.loops), "i")
            mesh.loops.foreach_get("vertex_index", faces)
            faces = faces.reshape(-1, 3)
            if not np.array_equal(faces, new[k + "__f"]):
                raise ValueError("Connectivity changed")
            trees[k] = BVHTree.FromPolygons(pts.tolist(), faces.tolist(), all_triangles=True)
            if any(
                i < j and not set(faces[i]).intersection(faces[j])
                for i, j in trees[k].overlap(trees[k])
            ):
                raise ValueError("Self contact " + k)
        overlaps = [
            (a, b) for a, x in trees.items() for b, y in trees.items() if a < b and x.overlap(y)
        ]
        report[str(t)] = {"parts": len(trees), "max_error_mm": max(errors), "overlaps": overlaps}
        print(t, report[str(t)], flush=True)
        if max(errors) > 0.0001 or overlaps:
            raise ValueError("Edited scene failed checks")
    Path("slider.json").write_text(json.dumps(report, indent=2))
    Path(str(DEST) + ".sha256").write_text(hashlib.sha256(DEST.read_bytes()).hexdigest() + "\n")


old, new = load("previous"), load("final")
create(old, new, load("density"))
verify(old, new)
