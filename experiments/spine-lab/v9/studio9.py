"""Build a reversible V8/V9 Blender scene in the restricted runtime. Run with blender.sh."""

import hashlib
import json
import os
import sys
import tempfile
import types
from pathlib import Path

import bpy
import numpy as np
from mathutils.bvhtree import BVHTree

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "v8"))
from studio8 import cards, guides, make_tool, panel_source, reading, snapshot
from validate_scene import arrays, checked, geometry, sha, verify, world, write

BASE = Path.cwd().parent / "round7"
GUIDED = Path.cwd().parent / "round8"
DEST = Path.cwd() / "anatomia.blend"
TARGETS = ("vertebrae_", "intervertebral_disc_")

# Extend only the trusted, local panel template. Nothing in the private data is executed.
PANEL = """
def positions(sc, ob):
    data = ob.data
    pts = np.empty((len(data.vertices), 3), "f")
    keys = data.shape_keys
    if keys is None:
        data.vertices.foreach_get("co", pts.ravel())
        return pts
    if sc["V9_mix"] not in (0.0, 1.0):
        raise ValueError("Use a checked endpoint")
    if not valid_keys(sc, ob):
        raise ValueError("Shape key controls have changed")
    keys.key_blocks[int(sc["V9_mix"])].data.foreach_get("co", pts.ravel())
    return pts


def valid_keys(sc, ob):
    keys = ob.data.shape_keys
    if keys is None:
        return "V9_key_hash" not in ob
    if "V9_key_hash" not in ob or len(keys.key_blocks) != 2 or not keys.use_relative:
        return False
    basis, candidate = keys.key_blocks
    return (not ob.show_only_shape_key and candidate.relative_key == basis
            and not candidate.vertex_group and not candidate.mute
            and candidate.value == sc["V9_mix"]
            and ob["V9_key_hash"] == key_hash(ob))


def key_hash(ob):
    h = hashlib.sha256()
    coords = np.empty(len(ob.data.vertices)*3, "f")
    for key in ob.data.shape_keys.key_blocks:
        key.data.foreach_get("co",coords)
        h.update(coords.tobytes())
    return h.hexdigest()


def switch(ctx, value):
    sc = ctx.scene
    sc["V9_mix"] = float(value)
    for name in ("MR_last", "MR_checked", "MR_readout_plane"):
        if name in sc:
            del sc[name]
    update(sc)
    if not all(clean(sc, o) for o in sc.objects if "MR_piece" in o):
        raise ValueError("Scene changed. Endpoint comparison unavailable")


def forward(sc, ob):
    if not clean(sc, ob) or "V9_motion_mm" not in ob.data.attributes:
        raise ValueError("Select a paired component")
    shifts = np.empty(len(ob.data.vertices), "f")
    ob.data.attributes["V9_motion_mm"].data.foreach_get("value", shifts)
    sc["MR_lookup"] = int(shifts.argmax())
    sample(sc, ob, False, True)


def display_controls(layout, sc, button):
    box = layout.box()
    box.label(text={0:"V8 baseline",1:"V9 candidate"}.get(sc["V9_mix"],"Intermediate · no contours"))
    row = box.row(align=True)
    button(row, "base", "Show V8")
    button(row, "trial", "Show V9")
    button(box, "V9 motion", "V9 vs V8 · indexed motion")
    box.label(text=f"Grey to gold · 0 to {sc['V9_scale']:.4f} mm")
    button(box, "v9peak", "Largest V9 vs V8 move")
    box.label(text="Outlines follow the active endpoint")
    box.label(text="Mint V8 · Lilac V9 · Amber V5")
"""


def sidebar(old):
    edits = [
        ('"version": (1, 2, 0)', '"version": (1, 3, 0)'),
        ("sc.get(MARK) != 8", "sc.get(MARK) != 9"),
        ("V8 review file", "V9 review file"),
        ("def clean(sc, ob):", PANEL + "\n\ndef clean(sc, ob):"),
        ("and not ob.data.shape_keys", "and valid_keys(sc, ob)"),
        ("or ob.modifiers or ob.data.shape_keys:", "or ob.modifiers:"),
        ('mesh.vertices.foreach_get("co", pts.ravel())', "pts = positions(sc, ob)"),
        ('ob.data.vertices.foreach_get("co", pts.ravel())', "pts = positions(sc, ob)"),
        ('other.data.vertices.foreach_get("co", v.ravel())', "v = positions(sc, other)"),
        (
            'if self.action == "reset":',
            """if self.action in {"base", "trial"}:
                switch(context, int(self.action == "trial"))
            elif self.action == "v9peak":
                forward(sc, context.active_object)
            elif self.action == "reset":""",
        ),
        ('{"Edge evidence", "Surface change"}', '{"Edge evidence", "Surface change", "V9 motion"}'),
        (
            'sc["MR_hit"] = LABELS[category]',
            """sc["MR_hit"] = "V8 " + LABELS[category]
    sc["V9_delta"] = attrs["V9_motion_mm"].data[idx].value if "V9_motion_mm" in attrs else 0.0
    sc["V9_pick"] = sc["V9_mix"]""",
        ),
        (
            'point = np.array(sc["MR_point_mm"])',
            """if sc.get("V9_pick") != sc["V9_mix"]:
        raise ValueError("Pick again after switching surfaces")
    point = np.array(sc["MR_point_mm"])""",
        ),
        (
            "draw_guide(l, ctx.active_object)",
            "display_controls(l, sc, button)\n        draw_guide(l, ctx.active_object)",
        ),
        ('"Edge evidence", "Edge evidence"', '"Edge evidence", "V8 edge evidence"'),
        ('"Surface change", "Distance to V5"', '"Surface change", "V8 distance to V5"'),
        ("Measure edit against V7", "Check mesh against V8"),
        ("Check one edited mesh", "Geometry audit"),
        ("Inspect a frozen V7 mesh", "Inspect active endpoint"),
        ("Peak movement ·", "V8 vs V5 peak ·"),
        ("Find largest vertex gap", "Largest V8 surface gap to V5"),
        ("Gap to V5 surface", "V8 gap to V5"),
        ("Indexed motion {sc['V7_motion']", "V8 vs V5 indexed {sc['V7_motion']"),
        (
            'a.label(text=f"Cursor snap',
            """a.label(text=f"V9 vs V8 indexed {sc['V9_delta']:.4f} mm")
            a.label(text=f"Cursor snap""",
        ),
        ('text="V7 outlines"', 'text="Active outlines"'),
        ("mm to V5", "mm V8 gap to V5"),
        ("against stored V7 positions", "against stored V8 positions"),
    ]
    # Insert helpers last so adaptations to the old coordinate reader do not affect them.
    script = old
    for src, dst in sorted(edits, key=lambda pair: pair[0] == "def clean(sc, ob):"):
        if src not in script:
            raise ValueError(f"Stale panel template at {src}")
        script = script.replace(src, dst)
    panel = types.ModuleType("tool9")
    exec(compile(script, "mr_review9.py", "exec"), panel.__dict__)  # noqa: S102
    return panel, script


def driver(sc, owner, field, expression, **inputs):
    drv = owner.driver_add(field).driver
    drv.type = "SCRIPTED"
    for name, prop in inputs.items():
        variable = drv.variables.new()
        variable.name = name
        variable.type = "SINGLE_PROP"
        target = variable.targets[0]
        target.id_type = "SCENE"
        target.id = sc
        target.data_path = '["' + prop + '"]'
    drv.expression = expression
    if not drv.is_simple_expression:
        raise ValueError("Invalid driver")


def motions(start, end):
    if start.keys() != end.keys():
        raise ValueError("Part list changed")
    fields = {}
    for name, (v, faces) in end.items():
        before, original = start[name]
        if (
            v.shape != before.shape
            or not np.array_equal(faces, original)
            or not np.isfinite(v).all()
        ):
            raise ValueError(f"Invalid geometry for {name}")
        if name.startswith(TARGETS):
            fields[name] = np.linalg.norm(v.astype(float) - before, axis=1).astype("f")
        elif not np.array_equal(before, v):
            raise ValueError(f"Changed fixed mesh {name}")
    return fields


def create_keys(sc, parts, fields, panel):
    limit = max(float(d.max()) for d in fields.values())
    sc["V9_scale"] = limit
    for name, shifts in fields.items():
        ob = sc.objects[name]
        mesh = ob.data
        if mesh.shape_keys or ob.modifiers or not np.allclose(np.array(ob.matrix_world), np.eye(4)):
            raise ValueError("Mesh has a preexisting transform or deformation")
        ob.shape_key_add(name="Basis", from_mix=False)
        candidate = ob.shape_key_add(name="V9 candidate", from_mix=False)
        candidate.data.foreach_set("co", (parts[name][0] / 1000).astype("f").ravel())
        ob["V9_key_hash"] = panel.key_hash(ob)
        driver(sc, candidate, "value", "mix", mix="V9_mix")
        attr = mesh.attributes.new("V9_motion_mm", "FLOAT", "POINT")
        attr.data.foreach_set("value", shifts)
        # Quantized group for selection only. It must never attenuate the keyed positions.
        normalized = shifts / max(limit, 1e-12)
        group = ob.vertex_groups.new(name="V9 motion · display only")
        bins = np.rint(100 * normalized).astype(int)
        for weight in np.unique(bins):
            group.add(np.flatnonzero(bins == weight).tolist(), int(weight) / 100, "REPLACE")
        color = mesh.color_attributes.new("V9 motion", "FLOAT_COLOR", "POINT")
        palette = np.array([[65, 80, 97], [48, 208, 195], [255, 196, 90]], float) / 255
        rgb = [np.interp(normalized, [0, 0.5, 1], c) for c in palette.T]
        color.data.foreach_set(
            "color_srgb", np.column_stack([*rgb, np.ones(len(shifts))]).astype("f").ravel()
        )
        ob["V9_peak"] = int(shifts.argmax())
        ob["Source"] = (
            "Basis = V8. V9 candidate is a relative shape key. Existing evidence is frozen at V8."
        )
        mesh.update()
    panel.update(sc)


def slices(sc, rows, parts):
    """Validate V9 lines against the source plane and target triangles before adding any curves."""
    col = bpy.data.collections.new("MRI · V9 centre contours")
    sc.collection.children.link(col)
    lilac = bpy.data.materials.new("V9 candidate curves")
    lilac.diffuse_color = (0.76, 0.35, 1, 1)
    curves = {}
    bvh = {}
    residual = 0.0

    def visibility(ob, i, endpoint):
        ob.animation_data_clear()
        driver(
            sc,
            ob,
            "hide_viewport",
            f"plane != {i} or enabled == 0 or mix != {endpoint}",
            plane="MR_plane",
            enabled="MR_outlines",
            mix="V9_mix",
        )

    for ob in list(sc.objects):
        if "MR_contour" in ob:
            visibility(ob, ob["MR_contour"], 0)
    with np.load(checked("v9_cuts.npz"), allow_pickle=False) as z:
        for key in z.files:
            idx, name, _ = key.split("__")
            i = int(idx)
            if not 1 <= i <= len(rows) or name not in parts:
                raise ValueError(f"Unrecognized section {key}")
            if name not in bvh:
                v, f = parts[name]
                bvh[name] = BVHTree.FromPolygons(v.tolist(), f.tolist(), all_triangles=True)
            points = z[key].astype(float)
            if (
                points.ndim != 2
                or points.shape[1] != 3
                or not len(points)
                or not np.isfinite(points).all()
            ):
                raise ValueError("Invalid section coordinates")
            a = np.asarray(rows[i - 1]["matrix"])
            normal = np.cross(a[:3, 0], a[:3, 1])
            plane_error = np.abs((points - a[:3, 3]) @ (normal / np.linalg.norm(normal))).max()
            distance = max(bvh[name].find_nearest(p)[3] for p in points.tolist())
            residual = max(residual, float(plane_error), distance)
            if residual > 0.0002:
                raise ValueError(f"Unexpected section {key}, discrepancy {residual}")
            if i not in curves:
                curve = bpy.data.curves.new(f"V9 outlines {i:02}", "CURVE")
                curve.dimensions = "3D"
                curve.bevel_depth = 0.00008
                curve.bevel_resolution = 0
                curve.resolution_u = 1
                curve.materials.append(lilac)
                ob = bpy.data.objects.new(curve.name, curve)
                ob["V9_contour"] = i
                ob.hide_render = True
                ob.hide_select = True
                ob.show_in_front = True
                col.objects.link(ob)
                visibility(ob, i, 1)
                curves[i] = curve
            line = curves[i].splines.new("POLY")
            line.points.add(len(points) - 1)
            line.points.foreach_set(
                "co", np.column_stack([points / 1000, np.ones(len(points))]).astype("f").ravel()
            )
    if set(curves) != set(range(1, len(rows) + 1)):
        raise ValueError("Missing section")
    return residual


def curve_digest(sc):
    h = hashlib.sha256()
    for ob in sorted((o for o in sc.objects if "V9_contour" in o), key=lambda o: o["V9_contour"]):
        h.update(str(ob["V9_contour"]).encode())
        h.update(np.asarray(ob.matrix_world).tobytes())
        for spline in ob.data.splines:
            p = np.empty((len(spline.points), 4), "f")
            spline.points.foreach_get("co", p.ravel())
            h.update(str(len(p)).encode())
            h.update(p.tobytes())
    return h.hexdigest()


def validate_mix(sc, rows, start, end, mix, panel):
    sc["V9_mix"] = mix
    panel.update(sc)
    parts = {k: ((1 - mix) * start[k][0] + mix * v, f) for k, (v, f) in end.items()}
    info = verify(sc, parts, rows)
    hidden = [c for c in bpy.data.collections if c.hide_viewport]
    try:
        for col in hidden:
            col.hide_viewport = False
        panel.update(sc)
        dg = bpy.context.evaluated_depsgraph_get()
        evaluated = {k: (world(sc.objects[k], dg), f) for k, (_, f) in parts.items()}
        check = geometry(evaluated)
        if not check["passed"]:
            raise ValueError(f"Contact in evaluated V9 mix {mix}: {check}")
    finally:
        for col in hidden:
            col.hide_viewport = True
        panel.update(sc)
    print("Reopened mix", mix, info["max_vertex_mm"], "mm. BVH passed.", flush=True)
    return info, check


def exercise(sc, panel, fields, rows, parts):
    def run(action):
        if bpy.ops.mr_review.action(action=action) != {"FINISHED"}:
            raise ValueError(action)

    topics = dict(panel.entries())
    if topics.keys() != cards().keys():
        raise ValueError("Incomplete guide")
    for name in parts:
        ob = sc.objects[name]
        if (ob["MR_guides"], ob["MR_cue"]) != reading(name) or not panel.clean(sc, ob):
            raise ValueError(f"Unexpected source {name}")
    images = [o for o in sc.objects if "MR_index" in o]
    lines = [
        o for o in sc.objects if any(k in o for k in ("MR_baseline", "MR_contour", "V9_contour"))
    ]
    sc["MR_previous"] = False
    sc["MR_outlines"] = True
    jumps = 0
    for action, prop in [("base", "MR_contour"), ("trial", "V9_contour")]:
        run(action)
        for i in range(1, len(rows) + 1):
            sc["MR_plane"] = i
            panel.update(sc)
            if [o.get(prop) for o in lines if o.visible_get()] != [i]:
                raise ValueError("Selected outline mismatch")
            if [o["MR_index"] for o in images if o.visible_get()] != [i]:
                raise ValueError("Selected plane mismatch")
        for name, delta in fields.items():
            ob = sc.objects[name]
            bpy.context.view_layer.objects.active = ob
            run("v9peak")
            i = int(delta.argmax())
            if sc["MR_vertex"] != i or abs(sc["V9_delta"] - float(delta[i])) > 1e-6:
                raise ValueError("Peak movement mismatch")
            reference = parts[name][0][i] if action == "trial" else ob.data.vertices[i].co[:]
            if action == "base":
                reference = np.array(reference) * 1000
            if np.linalg.norm(np.array(sc["MR_point_mm"]) - reference) > 0.0002:
                raise ValueError("Active point mismatch")
            if "V7_front" in ob:
                run("front")
                run("posterior")
            jumps += 1
    run("reset")
    for action in (
        "peak",
        "cursor",
        "lookup",
        "V9 motion",
        "Edge evidence",
        "Surface change",
        "reset",
        "audit",
    ):
        run(action)
    if sc["MR_crossings"] or sc["MR_flips"]:
        raise ValueError("Selected mesh audit failed")
    return {"topics": len(topics), "outline_toggles": 2 * len(rows), "peak_jumps": jumps}


def build():
    paths = {
        "baseline": BASE / "combined.npz",
        "planes": BASE / "planes.json",
        "scene": GUIDED / "anatomia.blend",
        "guide": GUIDED / "reopened.json",
        "candidate": Path("combined.npz"),
        "sections": Path("v9_cuts.npz"),
    }
    inputs = {key: sha(checked(path)) for key, path in paths.items()}
    prior = json.loads(paths["guide"].read_text())
    if (
        inputs["scene"] != prior["hash"]
        or inputs["baseline"] != prior["inputs"]["combined.npz"]
        or inputs["planes"] != prior["inputs"]["planes.json"]
    ):
        raise ValueError("Source mismatch")
    start, end = arrays(paths["baseline"]), arrays(paths["candidate"])
    fields = motions(start, end)
    rows = json.loads(paths["planes"].read_text())
    _, old = make_tool(panel_source())
    panel, script = sidebar(old)
    docs = guides()
    bpy.ops.wm.open_mainfile(filepath=str(checked(paths["scene"])), load_ui=True, use_scripts=False)
    sc = bpy.context.scene
    if sc.get("MR_review_build") != 8 or bpy.data.texts["mr_review8.py"].as_string() != old:
        raise ValueError("Unexpected V8 scene")
    verify(sc, start, rows)
    if snapshot(sc, panel) != prior["preserved_sha256"]:
        raise ValueError("Frozen baseline changed")
    sc.name = "V9 · Paired geometry"
    sc["MR_review_build"] = 9
    sc["Scope"] = (
        "V9 experimental geometry. Frozen V8 context and V5 reference. No anatomical validation."
    )
    sc["V9_mix"] = 1.0
    sc.id_properties_ui("V9_mix").update(
        min=0.0, max=1.0, description="0 = V8, 1 = V9. Use MR Review to switch."
    )
    create_keys(sc, end, fields, panel)
    residual = slices(sc, rows, end)
    panel.update(sc)
    line_hash = curve_digest(sc)
    print("Section check", residual, "mm", flush=True)
    verify(sc, end, rows)
    bpy.data.texts["mr_review8.py"].name = "mr_review9.py"
    docs["mr_review9.py"] = script
    docs["START HERE"] = """SPINE LAB    /    V9    /    PRIVATE REVIEW

V9 opens at the candidate endpoint. V8 is the unchanged Basis.
Run mr_review9.py manually with Alt-P inside the Text Editor.
In Layout use N > MR Review. Click Show V8 or Show V9.
Choose a mesh and Largest V9 vs V8 move. Inspect a covering plane.
The active outlines switch with the endpoint. Mint V8, lilac V9, optional amber V5.
The V9 motion palette and vertex group show indexed displacement only.
The group is for selection. Never assign it to the relative shape key.
V8 edge evidence, distance to V5 and regional jumps remain baseline data.
These stored fields cannot establish anatomy, tissue identity or clinical findings.
The geometry audit compares the selected mesh with V8. Use a separate copy for edits.
Only endpoints have measured outlines. The midpoint is a numerical collision check.
Shape keys are driven by V9_mix. Keep the inspected keys and drivers intact.
The V8 field guides, prompts and skills remain available. T1 additions are in the browser.
Context fragments have limited coverage. Keep the scene and images private.

""" + "".join(f"{i:02} · {r['name']} · slice {r['k']}\n" for i, r in enumerate(rows, 1))
    for name in ("mr_review9.py", "START HERE"):
        block = bpy.data.texts[name]
        block.clear()
        block.write(docs[name])
        block.use_module = False
        block.use_fake_user = True
    with tempfile.TemporaryDirectory(dir="temp") as temp:
        path = Path(temp).resolve() / DEST.name
        bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True, relative_remap=False)
        bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=True, use_scripts=False)
        sc = bpy.context.scene
        if sc["V9_mix"] != 1.0 or sc["MR_review_build"] != 9 or curve_digest(sc) != line_hash:
            raise ValueError("Endpoint or section mismatch")
        if snapshot(sc, panel) != prior["preserved_sha256"]:
            raise ValueError("Source images, baseline contours or Basis changed")
        for name, content in docs.items():
            block = bpy.data.texts[name]
            if block.use_module or block.as_string() != content:
                raise ValueError(f"Changed tool or guide {name}")
        checks = {}
        for mix in (0.0, 0.5, 1.0):
            info, check = validate_mix(sc, rows, start, end, mix, panel)
            checks[str(mix)] = {**check, "max_vertex_mm": info["max_vertex_mm"]}
        exact = geometry(end)
        if not exact["passed"]:
            raise ValueError(f"Candidate contact {exact}")
        panel.register()
        try:
            info.update(exercise(sc, panel, fields, rows, end))
        finally:
            panel.unregister()
        if {key: sha(checked(p)) for key, p in paths.items()} != inputs:
            raise ValueError("Input changed during verification")
        info.update(
            hash=sha(path),
            inputs=inputs,
            keyed_parts=len(fields),
            max_motion_mm=sc["V9_scale"],
            sections_sha256=line_hash,
            max_section_error_mm=residual,
            preserved_sha256=prior["preserved_sha256"],
            texts={k: hashlib.sha256(v.encode()).hexdigest() for k, v in docs.items()},
        )
        os.link(path, DEST)
        Path("anatomia.blend.sha256").write_text(info["hash"] + "\n")
        write(
            "inspection_all.json",
            {
                "digest": inputs["candidate"],
                "intersections": exact["between"],
                "self_contacts": exact["self"],
                "mixes": checks,
            },
        )
        write("reopened.json", info)
        print({k: v for k, v in info.items() if k not in ("texts", "inputs")}, flush=True)


if __name__ == "__main__":
    build()
