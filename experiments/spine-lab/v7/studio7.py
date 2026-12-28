"""Prepare and reopen a V7 experimental scene in the restricted Blender runtime."""

import hashlib
import sys
import types
from pathlib import Path

import bpy
import numpy as np

V6 = Path(__file__).resolve().parents[1] / "v6"
sys.path.insert(0, str(V6))
from build_scene import control, mark, read
from validate_scene import arrays, checked, sha, verify, write

DEST = Path("anatomia.blend").resolve()


def panel_source():
    # Derive the standalone text block from the frozen V6 tool. Fail on a mismatched template.
    script = (V6 / "mr_review.py").read_text()
    for source, dest in [
        ("V5", "V7"),
        ("V4", "V5"),
        ("V6", "V7"),
        ("sc.get(MARK) != 6", "sc.get(MARK) != 7"),
        ('"version": (1, 0, 0)', '"version": (1, 1, 0)'),
        (
            "elif self.action in VIEWS:",
            """elif self.action in {"front", "posterior"}:
                ob = context.active_object
                field = "V7_" + self.action
                if not clean(sc, ob) or field not in ob:
                    raise ValueError("No reliable partition for this mesh")
                sc["MR_lookup"] = ob[field]
                sample(sc, ob, False, True)
            elif self.action in VIEWS:""",
        ),
        (
            'a.label(text="Inspect a frozen spine mesh")',
            """a.label(text="Inspect a frozen V7 mesh")
        if ctx.active_object and "V7_front" in ctx.active_object:
            button(a, "front", "Peak movement · front")
            button(a, "posterior", "Peak movement · posterior")""",
        ),
        (
            'sc["MR_hit"] = LABELS[category]',
            """sc["MR_hit"] = LABELS[category]
    sc["V7_motion"] = attrs["V7_motion_mm"].data[idx].value""",
        ),
        (
            'a.label(text=f"Cursor snap',
            """a.label(text=f"Indexed motion {sc['V7_motion']:.4f} mm")
            a.label(text=f"Cursor snap""",
        ),
        (
            "l.prop(sc, '[\"MR_markers\"]'",
            """l.prop(sc, '["MR_previous"]', text="V5 reference outlines")
        l.prop(sc, '["MR_markers"]\'""",
        ),
        ('sc["MR_markers"] = False', 'sc["MR_markers"] = False\n    sc["MR_previous"] = False'),
    ]:
        if source not in script:
            raise ValueError("Unexpected V6 tool version")
        script = script.replace(source, dest)
    compile(script, "mr_review7.py", "exec")
    return script


def outlines(scene):
    data = read("v7_planes.json")
    if (
        data["model"] != sha("v7.npz")
        or data["cuts"] != sha("v7_cuts.npz")
        or data["planes"] != sha("planes.json")
    ):
        raise ValueError("Stale section")
    check = data["crosscheck"]
    if max(check["max_vertex_gap_mm"], check["max_path_difference_mm"]) > 0.005:
        raise ValueError("Section engines disagree")
    col = bpy.data.collections.new("MRI · V7 centre contours")
    scene.collection.children.link(col)
    gold = bpy.data.materials.new("V5 reference")
    gold.diffuse_color = (1, 0.46, 0.12, 1)
    mint = bpy.data.materials.new("V7 trial")
    mint.diffuse_color = (0.09, 0.9, 0.66, 1)
    for ob in list(scene.objects):
        if "MR_contour" not in ob:
            continue
        i = ob["MR_contour"]
        ob["MR_baseline"] = i
        del ob["MR_contour"]
        ob.data.materials.clear()
        ob.data.materials.append(gold)
        for spline in ob.data.splines:
            spline.material_index = 0
        ob.name = f"V5 reference {i:02}"
        control(scene, ob, i, "MR_previous")
    curves = {}
    with np.load(checked("v7_cuts.npz"), allow_pickle=False) as cuts:
        for key in cuts.files:
            index = int(key.split("__")[0])
            if index not in curves:
                curve = bpy.data.curves.new(f"V7 outlines {index:02}", "CURVE")
                curve.dimensions = "3D"
                curve.bevel_depth = 0.00008
                curve.bevel_resolution = 0
                curve.resolution_u = 1
                curve.materials.append(mint)
                ob = bpy.data.objects.new(curve.name, curve)
                ob["MR_contour"] = index
                ob.hide_render = True
                ob.hide_select = True
                ob.show_in_front = True
                col.objects.link(ob)
                control(scene, ob, index, "MR_outlines")
                curves[index] = curve
            line = curves[index].splines.new("POLY")
            xy = cuts[key] / 1000.0
            line.points.add(len(xy) - 1)
            line.points.foreach_set(
                "co", np.column_stack([xy, np.ones(len(xy))]).astype("f").ravel()
            )
    return sorted(curves)


def make():
    if DEST.exists():
        raise FileExistsError("Use a fresh run")
    bpy.ops.wm.open_mainfile(filepath=str(checked("input.blend")), load_ui=True, use_scripts=False)
    sc = bpy.context.scene
    planes = read("planes.json")
    verify(sc, arrays("layered.npz"), planes)
    sc.name = "V7 · Experimental review"
    sc["MR_review_build"] = 7
    sc["MR_previous"] = False
    sc["Scope"] = "V7 experimental surface. Mixed results. Compare with V5 and acquired images."
    sc["MR_scale"] = 0.1
    selection = read("selection.json")
    key = selection["chosen_for_review"]
    health = read("preflight.json")
    d = read("distances.json")
    q = read("support.json")
    regions = read("regions.json")
    combined = arrays("combined.npz")
    proposal = arrays("v7.npz")
    core = sha("v7.npz")
    if not (
        selection["inputs"][key]
        == health["inputs"][key]
        == regions["v7"]
        == q["model_sha256"]
        == d["inputs"]["new"]
        == core
        and d["inputs"]["old"] == sha("v5.npz")
        and d["field_sha256"] == sha("distances.npz")
        and q["support_sha256"] == sha("support.npz")
        and regions["fields"] == sha("regions.npz")
        and health["contacts"][key]["passed"]
        and read("inspection_all.json")["digest"] == sha("combined.npz")
    ):
        raise ValueError("Unexpected review inputs")
    script = panel_source()
    panel = types.ModuleType("v7_tool")
    exec(compile(script, "mr_review7.py", "exec"), panel.__dict__)  # noqa: S102  Local V6 tool with fixed substitutions only.
    with (
        np.load(checked("support.npz")) as support,
        np.load(checked("distances.npz")) as dist,
        np.load(checked("regions.npz")) as fields,
    ):
        for name, (v, f) in proposal.items():
            ob = sc.objects[name]
            mesh = ob.data
            co = (v / 1000).astype("f")
            ids = f.astype("i")
            mesh.vertices.foreach_set("co", co.ravel())
            mesh.attributes["MR_reference_m"].data.foreach_set("vector", co.ravel())
            for old in ["MR_evidence", "MR_gap_mm", "Edge evidence", "Surface change"]:
                mesh.attributes.remove(mesh.attributes[old])
            mark(ob, name, support[name], dist[name], sc["MR_scale"])
            motion = fields.get(name + "__motion", np.zeros(len(v), "f"))
            attr = mesh.attributes.new("V7_motion_mm", "FLOAT", "POINT")
            attr.data.foreach_set("value", motion.ravel())
            if name + "__front" in fields:
                att = mesh.attributes.new("V7_front_region", "INT", "POINT")
                att.data.foreach_set("value", fields[name + "__front"].astype("i"))
                for side in ("front", "posterior"):
                    ob["V7_" + side] = int(regions["parts"][name][side]["vertex"])
            mesh.update()
            ob["Source"] = (
                "V7 trial · " + key if name.startswith("vertebrae_") else "Preserved V5 geometry"
            )
            ob["MR_base_hash"] = hashlib.sha256(co.tobytes() + ids.tobytes()).hexdigest()
            ob["MR_signature"] = panel.fingerprint(ob)
    outlines(sc)
    panel.update(sc)
    for ob in sc.objects:
        if ob.select_get():
            ob.select_set(False)
    selected = max(regions["parts"], key=lambda k: regions["parts"][k]["whole"]["count"])
    ob = sc.objects[selected]
    ob.hide_set(False)
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    text = bpy.data.texts["mr_review.py"]
    text.name = "mr_review7.py"
    text.clear()
    text.write(script)
    text.use_module = False
    guide = bpy.data.texts["START HERE"]
    guide.clear()
    guide.write("""SPINE LAB    /    V7    /    PRIVATE STUDY

Experimental vertebral edit. The decision to replace V5 is on hold.
Run mr_review7.py once in the Text Editor, then return to Layout and use N > MR Review.
Peak movement selects an indexed vertex in a geometric region inferred from the canal.
Distance to V5 is the nearest surface gap. Indexed motion compares matching vertices.
Use a copy to test a new edit. All colours, regions and outlines are frozen.
Choose a covering slice to review the source. Mint contours follow V7, amber follows V5.
Toggle each outline separately. Keep the original plane centre when comparing.
The optional signal markers have no tissue identity. Muscle and vessel estimates are partial.
The two virtual regions of a vertebra are an inspection aid. They are not measured anatomy.
No diagnosis, contact or level confirmation is possible here. Keep this file private.

""")
    for i, r in enumerate(planes, 1):
        guide.write(f"{i:02} · {r['name']} · slice {r['k']}\n")
    bpy.ops.wm.save_as_mainfile(filepath=str(DEST), compress=True)
    Path(str(DEST) + ".sha256").write_text(sha(DEST) + "\n")
    bpy.ops.wm.open_mainfile(filepath=str(checked(DEST)), load_ui=True, use_scripts=False)
    sc = bpy.context.scene
    report = verify(sc, combined, planes)
    if bpy.data.texts["mr_review7.py"].as_string() != script:
        raise ValueError("Tool changed")
    panel.register()
    chosen = sc.objects[selected]
    if (
        not panel.clean(sc, chosen)
        or panel.edit_audit(sc, chosen) > 1e-6
        or sc["MR_crossings"]
        or sc["MR_flips"]
    ):
        raise ValueError("Baseline check failed")
    for op in ("Edge evidence", "Surface change", "reset", "peak", "lookup"):
        if bpy.ops.mr_review.action(action=op) != {"FINISHED"}:
            raise ValueError(op)
    tests = 0
    for name, record in regions["parts"].items():
        if "front" not in record:
            continue
        bpy.context.view_layer.objects.active = sc.objects[name]
        for side in ("front", "posterior"):
            if (
                bpy.ops.mr_review.action(action=side) != {"FINISHED"}
                or sc["MR_vertex"] != record[side]["vertex"]
                or abs(sc["V7_motion"] - record[side]["max_mm"]) > 1e-5
            ):
                raise ValueError("Regional cursor mismatch")
            tests += 1
    for flag, prop, other in [
        ("MR_outlines", "MR_contour", "MR_baseline"),
        ("MR_previous", "MR_baseline", "MR_contour"),
    ]:
        sc[flag] = True
        for i in range(1, len(planes) + 1):
            sc["MR_plane"] = i
            panel.update(sc)
            shown = [ob for ob in sc.objects if (prop in ob or other in ob) and ob.visible_get()]
            if len(shown) != 1 or shown[0].get(prop) != i:
                raise ValueError("Outline mismatch")
        sc[flag] = False
    panel.unregister()
    report.update(
        hash=sha(DEST),
        regional_jumps=tests,
        outline_toggles=2 * len(planes),
        recipe=key,
        decision=read("validation.json")["decision"],
    )
    write("reopened.json", report)
    print(report, flush=True)


if __name__ == "__main__":
    make()
