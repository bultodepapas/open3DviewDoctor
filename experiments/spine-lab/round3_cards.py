"""Additional private scene with packed, physically registered MRI cards."""

import base64
import hashlib
import json
import tempfile
from pathlib import Path

import bpy
import numpy as np

OUT = Path("columna-con-cortes.blend").resolve()
FIELD = "Corte RM"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def trusted(name):
    path = Path(name)
    if digest(path) != Path(name + ".sha256").read_text().strip():
        raise ValueError("Input changed")
    return path.resolve()


def load(path):
    bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=True, use_scripts=False)
    return bpy.context.scene


def image_card(sc, stack, index, row, folder):
    name = f"RM {index:02} · {row['series']} · {row['number']:02}"
    path = folder / f"plane-{index:03}.png"
    path.write_bytes(base64.b64decode(row["png"], validate=True))
    image = bpy.data.images.load(str(path), check_existing=False)
    image.name = name
    image.pack()
    image.filepath = "//referencias/" + path.name
    mat = bpy.data.materials.new(name)
    if bpy.app.version < (5, 0, 0):
        mat.use_nodes = True
    nodes = mat.node_tree.nodes
    nodes.clear()
    output = nodes.new("ShaderNodeOutputMaterial")
    emission = nodes.new("ShaderNodeEmission")
    texture = nodes.new("ShaderNodeTexImage")
    texture.image = image
    texture.interpolation = "Linear"
    mat.node_tree.links.new(texture.outputs["Color"], emission.inputs["Color"])
    mat.node_tree.links.new(emission.outputs[0], output.inputs["Surface"])
    nodes.active = texture
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata((np.asarray(row["corners_mm"]) / 1000).tolist(), [], [(0, 3, 2, 1)])
    uv = mesh.uv_layers.new()
    for loop in mesh.loops:
        uv.data[loop.index].uv = ((0, 1), (1, 1), (1, 0), (0, 0))[loop.vertex_index]
    mesh.materials.append(mat)
    mesh.update()
    ob = bpy.data.objects.new(name, mesh)
    stack.objects.link(ob)
    ob.hide_render = True
    ob.hide_select = True
    ob["Plano"] = index
    ob["Origen"] = "Visualización de RM en 8 bits. Registro estimado."
    driver = ob.driver_add("hide_viewport").driver
    driver.type = "SCRIPTED"
    var = driver.variables.new()
    var.name = "plano"
    var.type = "SINGLE_PROP"
    t = var.targets[0]
    t.id_type = "SCENE"
    t.id = sc
    t.data_path = '["' + FIELD + '"]'
    # A single built-in driver comparison, evaluated even with Python auto-execution off.
    driver.expression = f"plano != {index}"
    if not driver.is_simple_expression:
        raise RuntimeError("Unexpected driver expression")


def create(rows):
    sc = load(trusted("columna-editable.blend"))
    folder = bpy.data.collections.new("RM · Planos registrados")
    sc.collection.children.link(folder)
    stacks = {}
    sc[FIELD] = sum(row["series"] == rows[0]["series"] for row in rows) // 2 + 1
    sc.id_properties_ui(FIELD).update(
        min=0,
        max=len(rows),
        soft_min=0,
        soft_max=len(rows),
        description="Elige el número RM de la lista. 0 oculta los planos",
    )
    with tempfile.TemporaryDirectory(dir=Path("temp").resolve()) as tmp:
        for idx, row in enumerate(rows, 1):
            title = row["series"]
            if title not in stacks:
                stack = bpy.data.collections.new("RM · " + title)
                folder.children.link(stack)
                stacks[title] = stack
            image_card(sc, stacks[title], idx, row, Path(tmp))
    guide = bpy.data.texts.new("LEEME · Cortes privados")
    guide.write("""Archivo privado. Contiene imágenes de la resonancia en 8 bits.
Propiedades de escena → Propiedades personalizadas → Corte RM
Usa 0 para ocultarlas. Ajuste V3 mezcla las dos versiones de la malla.
Usa vista sólida con color Textura. Los planos no aparecen en el render.
Los números de la izquierda son los que acepta Corte RM.
La posición viene del registro y puede contener errores. Uso educativo.

""")
    for title in stacks:
        ids = [i for i, r in enumerate(rows, 1) if r["series"] == title]
        guide.write(f"{min(ids):02}–{max(ids):02}   {title}\n")
    pts = np.array(rows[sc[FIELD] - 1]["corners_mm"]) / 1000.0
    centre = pts.mean(axis=0)
    width = max(np.linalg.norm(pts[1] - pts[0]), np.linalg.norm(pts[3] - pts[0]))
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                space = area.spaces.active
                space.overlay.show_overlays = False
                space.shading.type = "SOLID"
                space.shading.color_type = "TEXTURE"
                space.clip_start = 0.001
                space.region_3d.view_location = centre
                space.region_3d.view_distance = width * 1.45
                space.region_3d.view_rotation = sc.camera.matrix_world.to_quaternion()
                space.region_3d.view_perspective = "ORTHO"
            if area.type == "PROPERTIES":
                area.spaces.active.context = "SCENE"
    bpy.context.preferences.filepaths.save_version = 0
    bpy.context.view_layer.update()
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT), compress=True)
    print(guide.as_string(), flush=True)


def verify(rows):
    sc = load(OUT)
    views = [a.spaces.active for a in bpy.context.screen.areas if a.type == "VIEW_3D"]
    if not views or any(
        view.shading.color_type != "TEXTURE" or view.region_3d.view_distance > 1 for view in views
    ):
        raise ValueError("Saved viewport framing")
    planes = {int(obj["Plano"]): obj for obj in sc.objects if "Plano" in obj}
    if len(planes) != len(rows):
        raise ValueError("Incomplete stack")
    worst = 0.0
    for i, row in enumerate(rows, 1):
        obj = planes[i]
        mesh = obj.data
        img = mesh.materials[0].node_tree.nodes.active.image
        if (
            not img.packed_file
            or list(img.size) != row["size"]
            or img.packed_file.data != base64.b64decode(row["png"])
        ):
            raise ValueError("Invalid packed data")
        pts = np.array([tuple(obj.matrix_world @ v.co) for v in mesh.vertices]) * 1000
        worst = max(worst, float(np.linalg.norm(pts - row["corners_mm"], axis=1).max()))
        for loop in mesh.loops:
            uv = mesh.uv_layers.active.data[loop.index].uv
            if tuple(uv) != ((0, 1), (1, 1), (1, 0), (0, 0))[loop.vertex_index]:
                raise ValueError("Texture orientation")
    if worst > 0.0001:
        raise ValueError("Plane moved")
    for i in range(len(rows) + 1):
        sc[FIELD] = i
        sc.update_tag()
        bpy.context.view_layer.update()
        visible = [k for k, obj in planes.items() if obj.visible_get()]
        if visible != ([i] if i else []):
            raise ValueError(f"Visibility of plane {i}: {visible}")
    report = {
        "planes": len(rows),
        "worst_mm": worst,
        "selector_states": len(rows) + 1,
        "packed": True,
    }
    print(report)
    Path("cards.json").write_text(json.dumps(report, indent=2))
    Path(str(OUT) + ".sha256").write_text(digest(OUT) + "\n")


rows = json.loads(trusted("planes.json").read_text())
create(rows)
verify(rows)
