"""Construct a fixed English review copy with physical cross-sections and point attributes."""

import json
from pathlib import Path

import bpy
import mr_review as panel
import numpy as np
from validate_scene import arrays, checked, sha, verify, write

HERE = Path(__file__).resolve().parent
DEST = Path("review.blend").resolve()
NAMES = {
    "Hueso": "Bone",
    "Discos": "Discs",
    "Canal y médula": "Canal and cord",
    "Estudio": "Studio",
    "Vasos · parciales": "Vessels · partial",
    "RM · Planos registrados": "MRI · registered planes",
    "RM · Contraste puntual": "MRI · unlabelled signal",
    "Sagital": "Sagittal",
    "Músculos · grupo": "Muscles · group",
    "RM · ": "MRI · ",
    "Marfil": "Ivory",
    "Multífido": "Multifidus",
    "Médula": "Cord",
    "Señal en T2": "T2 signal",
    "Psoas mayor": "Psoas major",
    "Fibrocartílago": "Disc",
    "Cuadrado lumbar": "Quadratus lumborum",
    "Erector de la columna": "Erector spinae",
    "Vena cava inferior": "Inferior vena cava",
    "Luz ambiente": "Ambient",
    "Cámara": "Camera",
    "ortográfica": "orthographic",
    "Principal": "Key",
    "Relleno": "Fill",
    "Perfil": "Rim",
}


def english(text):
    for src, dst in NAMES.items():
        text = text.replace(src, dst)
    return text


def read(name):
    return json.loads(checked(name).read_text())


def control(sc, ob, index, flag=None):
    ob.animation_data_clear()
    d = ob.driver_add("hide_viewport").driver
    d.type = "SCRIPTED"
    props = [("plane", "MR_plane")]
    if flag:
        props.append(("enabled", flag))
    for name, prop in props:
        var = d.variables.new()
        var.name = name
        var.type = "SINGLE_PROP"
        t = var.targets[0]
        t.id_type = "SCENE"
        t.id = sc
        t.data_path = '["' + prop + '"]'
    d.expression = f"plane != {index}" + (" or enabled == 0" if flag else "")
    if not d.is_simple_expression:
        raise ValueError("Unsafe driver")


def guide(sc, rows):
    for t in list(bpy.data.texts):
        bpy.data.texts.remove(t)
    info = bpy.data.texts.new("START HERE")
    info.write("""MR REVIEW   /   V6   /   PRIVATE
The saved anatomy is the unchanged V5 baseline. This file contains private MRI pixels.
No script runs automatically. Scene properties work without the sidebar.
Open the Scripting workspace. Select mr_review.py in the Text Editor, review it and run it
with Alt-P inside that editor. Return to Layout and open N > MR Review.
Select a disc, then Find largest vertex gap. Jump to a covering plane. To inspect any
other spot, position the 3D cursor with Shift + right click and use Nearest vertex.
The web viewer shares the same zero-based IDs. Set Vertex ID and select Locate web vertex ID.
For a one-mesh edit on a copy, use Measure edit against V5 in Object Mode. This only checks
geometry, does not validate anatomy, and will reject topology changes.
Restore 3D materials clears the display. To compare a native plane without the toolbar,
set MR_plane in Scene properties, and toggle MR_outlines. 0 hides the images.
If a label is absent, that structure is outside this analysis.
Grey = insufficient reliable profiles. Blue = one orientation. Teal = repeated edge.
Orange = disagreement. Interpolated colours between vertices are a display effect.
Distance to V4 is unsigned closest triangle distance. Neither map measures anatomical error.
Optional T2 points mark local image signal only. They carry no tissue identity.
Only the fixed V5 core is sectioned. Muscles and vessels are partial context layers.
Use copies for editing. Rebuild all attributes after any change to geometry.
\n""")
    for i, row in enumerate(rows, 1):
        info.write(f"{i:02} · {row['name']} · slice {row['k']}\n")
    script = bpy.data.texts.new("mr_review.py")
    script.write((HERE / "mr_review.py").read_text())
    script.use_module = False


def mark(ob, key, code, gap, limit):
    mesh = ob.data
    for name, typ, values in [
        ("MR_evidence", "INT", code.astype("i")),
        ("MR_gap_mm", "FLOAT", gap.astype("f")),
    ]:
        attr = mesh.attributes.new(name, typ, "POINT")
        attr.data.foreach_set("value", values)
    palette = np.array([[121, 133, 146], [120, 171, 239], [69, 220, 190], [250, 147, 84]]) / 255.0
    t = np.minimum(gap / limit, 1.0)
    colors = np.array([[48, 69, 92], [66, 212, 192], [255, 206, 118]]) / 255.0
    gradient = np.stack([np.interp(t, [0, 0.5, 1.0], col) for col in colors.T], axis=1)
    for name, color in [("Edge evidence", palette[code]), ("Surface change", gradient)]:
        attr = mesh.color_attributes.new(name, "FLOAT_COLOR", "POINT")
        rgba = np.column_stack([color, np.ones(len(code))]).astype("f")
        attr.data.foreach_set("color_srgb", rgba.ravel())
    ob["MR_legend"] = "0 insufficient, 1 single view, 2 corroborated, 3 conflict"
    ob["MR_max_gap_mm"] = float(gap.max())


def add_contours(sc, rows):
    report = read("cuts.json")
    if (
        report["geometry"] != sha("v5.npz")
        or report["archive"] != sha("cuts.npz")
        or report["planes"] != sha("planes.json")
    ):
        raise ValueError("Stale contours")
    col = bpy.data.collections.new("MRI · V5 centre contours")
    sc.collection.children.link(col)
    mats = []
    for label, color in [
        ("Disc", (0.12, 0.9, 0.73)),
        ("Canal", (0.99, 0.56, 0.17)),
        ("Bone", (0.71, 0.45, 0.99)),
    ]:
        m = bpy.data.materials.new(label + " outline")
        m.diffuse_color = (*color, 1)
        mats.append(m)
    curves = {}
    with np.load(checked("cuts.npz"), allow_pickle=False) as archive:
        for key in archive.files:
            number, name, _ = key.split("__")
            i = int(number)
            if i not in curves:
                geo = bpy.data.curves.new("Outlines " + f"{i:02}", "CURVE")
                geo.dimensions = "3D"
                geo.bevel_depth = 0.000095
                geo.bevel_resolution = 0
                geo.resolution_u = 1
                for m in mats:
                    geo.materials.append(m)
                obj = bpy.data.objects.new(geo.name, geo)
                obj["MR_contour"] = i
                obj.hide_render = True
                obj.hide_select = True
                obj.show_in_front = True
                col.objects.link(obj)
                control(sc, obj, i, "MR_outlines")
                curves[i] = geo
            pts = archive[key] / 1000.0
            line = curves[i].splines.new("POLY")
            line.points.add(len(pts) - 1)
            line.points.foreach_set(
                "co", np.column_stack([pts, np.ones(len(pts))]).astype("f").ravel()
            )
            line.material_index = (
                0 if name.startswith("intervertebral") else 1 if name.startswith("spinal") else 2
            )
    return sorted(curves)


def build(parts, rows):
    bpy.ops.wm.open_mainfile(filepath=str(checked("input.blend")), load_ui=True, use_scripts=False)
    sc = bpy.context.scene
    verify(sc, parts, rows)
    sc.name = "MR Review"
    for p in list(sc.keys()):
        del sc[p]
    sc[panel.MARK] = 6
    sc["MR_plane"] = 0
    sc.id_properties_ui("MR_plane").update(
        min=0, max=len(rows), description="MRI plane index. Zero hides the cards"
    )
    sc["MR_outlines"] = False
    sc["MR_markers"] = False
    sc["MR_style"] = "Materials"
    sc["Scope"] = "Educational. Inferred levels, partial tissues, private native images."
    cloud = np.concatenate([p[0] for p in parts.values()]) / 1000
    sc["MR_home"] = ((cloud.min(0) + cloud.max(0)) / 2).tolist()
    support = read("support.json")
    distance = read("distances.json")
    if (
        support["model_sha256"] != sha("v5.npz")
        or distance["inputs"]["new"] != sha("v5.npz")
        or distance["inputs"]["old"] != sha("v4.npz")
        or distance["field_sha256"] != sha("distances.npz")
        or support["support_sha256"] != sha("support.npz")
    ):
        raise ValueError("Stale measurements")
    with (
        np.load(checked("support.npz"), allow_pickle=False) as evidence,
        np.load(checked("distances.npz"), allow_pickle=False) as dist,
    ):
        sc["MR_scale"] = max(
            0.05, float(np.ceil(max(float(dist[k].max()) for k in dist.files) * 20) / 20)
        )
        sc["MR_piece_count"] = len(parts)
        sc["MR_lookup"] = 0
        sc.id_properties_ui("MR_lookup").update(
            min=0,
            max=max(len(a) for a, b in parts.values()) - 1,
            description="Zero-based vertex number on the active mesh",
        )
        for ob in list(sc.objects):
            old = dict(ob.items())
            for prop in list(ob.keys()):
                del ob[prop]
            if "Plano" in old:
                i = int(old["Plano"])
                row = rows[i - 1]
                ob["MR_index"] = i
                ob["MR_series"] = row["key"]
                ob["MR_size"] = row["size"]
                ob["MR_matrix"] = np.array(row["matrix"]).ravel().tolist()
                ob["MR_thickness"] = float(row["thickness"])
                ob.name = f"MRI {i:02} · {row['name']} · {row['k']:02}"
                ob.data.name = ob.name
                material = ob.data.materials[0]
                material.name = ob.name
                material.node_tree.nodes.active.image.name = ob.name
                control(sc, ob, i)
                ob["MR_signature"] = panel.fingerprint(ob)
            elif "Solo plano" in old:
                i = int(old["Solo plano"])
                ob["MR_signal"] = i
                ob.name = f"T2 contrast · {i:02}"
                ob.data.name = ob.name
                control(sc, ob, i, "MR_markers")
            elif ob.name in parts:
                ob["MR_piece"] = True
                if ob.data.shape_keys:
                    ob.shape_key_clear()
                ob["MR_signature"] = panel.fingerprint(ob)
                ob["Source"] = "Fixed V5 core" if ob.name in evidence else "Partial V5 context"
                if ob.name in evidence:
                    mark(ob, ob.name, evidence[ob.name], dist[ob.name], sc["MR_scale"])
                if not np.allclose(np.array(ob.matrix_world), np.eye(4), atol=1e-10):
                    raise ValueError("Expected identity object transform")
                co = np.empty((len(ob.data.vertices), 3), "f")
                ids = np.empty(len(ob.data.loops), "i")
                ob.data.vertices.foreach_get("co", co.ravel())
                ob.data.loops.foreach_get("vertex_index", ids)
                ob["MR_base_hash"] = panel.hashlib.sha256(co.tobytes() + ids.tobytes()).hexdigest()
                ref = ob.data.attributes.new("MR_reference_m", "FLOAT_VECTOR", "POINT")
                ref.data.foreach_set("vector", co.ravel())
            else:
                ob.name = english(ob.name)
    for group in [
        bpy.data.collections,
        bpy.data.lights,
        bpy.data.cameras,
        bpy.data.worlds,
        bpy.data.materials,
    ]:
        for item in group:
            item.name = english(item.name)
    guide(sc, rows)
    outlines = add_contours(sc, rows)
    panel.update(sc)
    for obj in sc.objects:
        if obj.select_get():
            obj.select_set(False)
    discs = sorted(k for k in parts if k.startswith("intervertebral_disc_L"))
    chosen = sc.objects[discs[-2] if len(discs) > 1 else next(iter(distance["parts"]))]
    chosen.select_set(True)
    bpy.context.view_layer.objects.active = chosen
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "TEXT_EDITOR":
                area.spaces.active.text = bpy.data.texts["START HERE"]
            if area.type == "PROPERTIES":
                area.spaces.active.context = "SCENE"
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(DEST), compress=True)
    Path(str(DEST) + ".sha256").write_text(sha(DEST) + "\n")
    return outlines, chosen.name


def test(parts, rows, outlines, chosen):
    bpy.ops.wm.open_mainfile(filepath=str(checked(DEST)), load_ui=True, use_scripts=False)
    ctx = bpy.context
    sc = ctx.scene
    print("screen", ctx.screen, flush=True)
    report = verify(sc, parts, rows)
    if bpy.data.texts["mr_review.py"].as_string() != (HERE / "mr_review.py").read_text():
        raise ValueError("The embedded tool changed")
    panel.register()
    # Exercise the actual registered operator in the reopened file with script auto-run disabled.
    for mode in ["Edge evidence", "Surface change", "reset", "peak", "cursor"]:
        if bpy.ops.mr_review.action(action=mode) != {"FINISHED"}:
            raise ValueError(mode)
    if sc["MR_offset"] > 0.0001:
        raise ValueError("Inconsistent cursor snap")
    ob = sc.objects[chosen]
    if not panel.clean(sc, ob):
        raise ValueError("Stale readout")
    idx = sc["MR_vertex"]
    sc["MR_lookup"] = idx
    if bpy.ops.mr_review.action(action="lookup") != {"FINISHED"} or idx != sc["MR_vertex"]:
        raise ValueError("Lookup failed")
    if panel.edit_audit(sc, ob) > 1e-6 or sc["MR_crossings"] or sc["MR_flips"]:
        raise ValueError(
            f"Untouched control {sc['MR_crossings']} intersections {sc['MR_flips']} turns {sc['MR_edit_mm']} mm"
        )
    old = ob.location.copy()
    ob.location.x += 0.001
    panel.update(sc)
    if panel.clean(sc, ob):
        raise ValueError("Moved object passed")
    moved = panel.edit_audit(sc, ob)
    if abs(moved - 1) > 0.0001:
        raise ValueError("Failed unit displacement control")
    report["injected_translation_mm"] = moved
    ob.location = old
    panel.update(sc)
    old_point = ob.data.vertices[idx].co.copy()
    ob.data.vertices[idx].co.x += 0.00025
    ob.data.update()
    panel.update(sc)
    local = panel.edit_audit(sc, ob)
    if abs(local - 0.25) > 0.0001 or sc["MR_edit_vertex"] != idx:
        raise ValueError("Bad local edit readout")
    report["injected_vertex_mm"] = local
    ob.data.vertices[idx].co = old_point
    ob.data.update()
    panel.update(sc)
    tests = {}
    for family in panel.VIEWS:
        try:
            card = panel.align(ctx, family)
            if not card.visible_get():
                raise ValueError("Card invisible")
            tests[family] = card.name
        except ValueError as e:
            if not str(e).startswith("Outside"):
                raise
            tests[family] = "uncovered"
    panel.reset_scene(ctx)
    # Exercise missing-coverage and preflight guards without saving these edits.
    try:
        panel.nearest(sc, "source", np.array([1e6, 1e6, 1e6]))
    except ValueError as error:
        if not str(error).startswith("Outside"):
            raise
    else:
        raise ValueError("Out-of-field point accepted")
    report["outside_field_blocked"] = True
    cards = [o for o in sc.objects if "MR_index" in o]
    contours = [o for o in sc.objects if "MR_contour" in o]
    sc["MR_outlines"] = True
    for i in range(len(rows) + 1):
        sc["MR_plane"] = i
        panel.update(sc)
        if [o["MR_index"] for o in cards if o.visible_get()] != ([i] if i else []):
            raise ValueError("Card driver error")
        if [o["MR_contour"] for o in contours if o.visible_get()] != ([i] if i in outlines else []):
            raise ValueError("Outline driver error")
    panel.unregister()
    report.update(
        jumps=tests, outline_planes=len(outlines), moved_object_blocked=True, sha256=sha(DEST)
    )
    print(report)
    write("review.json", report)


if __name__ == "__main__":
    p = arrays("layered.npz")
    planes = read("planes.json")
    result = build(p, planes)
    test(p, planes, *result)
