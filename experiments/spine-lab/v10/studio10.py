"""Build the V10 endpoint over an immutable V8 Basis. Run only through blender.sh."""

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
sys.path.insert(0, str(HERE.parent / "v9"))
from studio9 import (
    BASE,
    DEST,
    GUIDED,
    cards,
    driver,
    guides,
    make_tool,
    motions,
    panel_source,
    reading,
    sidebar,
    snapshot,
)
from validate_scene import arrays, checked, geometry, sha, verify, world, write


def controls(old):
    """Adapt the trusted tool template only. The archived script is compared, never run."""
    _, script = sidebar(old)
    edits = [
        ("V9", "V10"),
        ("v9peak", "v10peak"),
        ("sc.get(MARK) != 9", "sc.get(MARK) != 10"),
        ('"version": (1, 3, 0)', '"version": (1, 4, 0)'),
        (
            '    button(box, "v10peak", "Largest V10 vs V8 move")',
            """
    active = bpy.context.active_object
    if active and "V10_max_mm" in active:
        if active["V10_max_mm"] > 0.0:
            box.label(text=f"Part peak {active['V10_max_mm']:.4f} mm")
            button(box, "v10peak", "Largest V10 vs V8 move")
        else:
            box.label(text="This part retains its V8 geometry")
    box.label(text=f"{sc['V10_changed']} changed of {sc['V10_paired']} paired parts")""",
        ),
    ]
    for original, replacement in edits:
        if original not in script:
            raise ValueError(f"Unexpected tool template at {original}")
        script = script.replace(original, replacement)
    panel = types.ModuleType("tool10")
    exec(compile(script, "mr_review10.py", "exec"), panel.__dict__)  # noqa: S102
    return panel, script


def methods():
    """Keep the V9 references available for inspection as ordinary text, outside the V8 catalog."""
    skill = HERE.parent / "v9/skills/mr-surface-review"
    paths = [
        skill / "references" / f"{k}.md" for k in ("geometry", "imaging", "blender", "transfer")
    ]
    paths.extend([skill / "SKILL.md", skill / "prompts.txt"])
    return {"Methods " + p.name: p.read_text() for p in paths}


def create_keys(sc, parts, fields, panel):
    limit = max(float(d.max()) for d in fields.values())
    sc["V10_scale"] = limit
    sc["V10_changed"] = sum(bool(d.any()) for d in fields.values())
    sc["V10_paired"] = len(fields)
    for name, shifts in fields.items():
        ob = sc.objects[name]
        mesh = ob.data
        if mesh.shape_keys or ob.modifiers or not np.allclose(np.array(ob.matrix_world), np.eye(4)):
            raise ValueError("Mesh has a preexisting transform or deformation")
        ob.shape_key_add(name="Basis", from_mix=False)
        candidate = ob.shape_key_add(name="V10 candidate", from_mix=False)
        # Unmoved vertices must match Basis bit for bit, including conversion rounding.
        coords = np.empty((len(shifts), 3), dtype="f")
        mesh.vertices.foreach_get("co", coords.ravel())
        moved = shifts > 0
        coords[moved] = parts[name][0][moved] / 1000
        candidate.data.foreach_set("co", coords.ravel())
        ob["V10_max_mm"] = float(shifts.max())
        ob["V10_key_hash"] = panel.key_hash(ob)
        driver(sc, candidate, "value", "mix", mix="V10_mix")
        attr = mesh.attributes.new("V10_motion_mm", "FLOAT", "POINT")
        attr.data.foreach_set("value", shifts)
        # Quantized group for selection only. It must never attenuate the keyed positions.
        normalized = shifts / max(limit, 1e-12)
        group = ob.vertex_groups.new(name="V10 motion · display only")
        bins = np.rint(100 * normalized).astype(int)
        for weight in np.unique(bins):
            group.add(np.flatnonzero(bins == weight).tolist(), int(weight) / 100, "REPLACE")
        color = mesh.color_attributes.new("V10 motion", "FLOAT_COLOR", "POINT")
        palette = np.array([[65, 80, 97], [48, 208, 195], [255, 196, 90]], float) / 255
        rgb = [np.interp(normalized, [0, 0.5, 1], c) for c in palette.T]
        color.data.foreach_set(
            "color_srgb", np.column_stack([*rgb, np.ones(len(shifts))]).astype("f").ravel()
        )
        ob["V10_peak"] = int(shifts.argmax())
        ob["Source"] = (
            "Basis = V8. V10 candidate is a relative shape key. Existing evidence is frozen at V8."
        )
        mesh.update()
    panel.update(sc)


def slices(sc, rows, parts):
    """Validate V10 lines against the source plane and target triangles before adding any curves."""
    col = bpy.data.collections.new("MRI · V10 centre contours")
    sc.collection.children.link(col)
    lilac = bpy.data.materials.new("V10 candidate curves")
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
            mix="V10_mix",
        )

    for ob in list(sc.objects):
        if "MR_contour" in ob:
            visibility(ob, ob["MR_contour"], 0)
    with np.load(checked("v10_cuts.npz"), allow_pickle=False) as z:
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
                curve = bpy.data.curves.new(f"V10 outlines {i:02}", "CURVE")
                curve.dimensions = "3D"
                curve.bevel_depth = 0.00008
                curve.bevel_resolution = 0
                curve.resolution_u = 1
                curve.materials.append(lilac)
                ob = bpy.data.objects.new(curve.name, curve)
                ob["V10_contour"] = i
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
    for ob in sorted((o for o in sc.objects if "V10_contour" in o), key=lambda o: o["V10_contour"]):
        h.update(str(ob["V10_contour"]).encode())
        h.update(np.asarray(ob.matrix_world).tobytes())
        for spline in ob.data.splines:
            p = np.empty((len(spline.points), 4), "f")
            spline.points.foreach_get("co", p.ravel())
            h.update(str(len(p)).encode())
            h.update(p.tobytes())
    return h.hexdigest()


def validate_mix(sc, rows, start, end, mix, panel):
    sc["V10_mix"] = mix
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
            raise ValueError(f"Contact in evaluated V10 mix {mix}: {check}")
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
        o for o in sc.objects if any(k in o for k in ("MR_baseline", "MR_contour", "V10_contour"))
    ]
    sc["MR_previous"] = False
    sc["MR_outlines"] = True
    jumps = 0
    for action, prop in [("base", "MR_contour"), ("trial", "V10_contour")]:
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
            if not delta.any():
                if ob["V10_max_mm"] != 0 or not np.array_equal(
                    panel.positions(sc, ob), np.asarray([v.co[:] for v in ob.data.vertices])
                ):
                    raise ValueError("Stationary part moved")
                continue
            run("v10peak")
            i = int(delta.argmax())
            if sc["MR_vertex"] != i or abs(sc["V10_delta"] - float(delta[i])) > 1e-6:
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
        "V10 motion",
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
        "sections": Path("v10_cuts.npz"),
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
    panel, script = controls(old)
    docs = {**guides(), **methods()}
    bpy.ops.wm.open_mainfile(filepath=str(checked(paths["scene"])), load_ui=True, use_scripts=False)
    sc = bpy.context.scene
    if sc.get("MR_review_build") != 8 or bpy.data.texts["mr_review8.py"].as_string() != old:
        raise ValueError("Unexpected V8 scene")
    verify(sc, start, rows)
    if snapshot(sc, panel) != prior["preserved_sha256"]:
        raise ValueError("Frozen baseline changed")
    sc.name = "V10 · Paired geometry"
    sc["MR_review_build"] = 10
    sc["Scope"] = (
        "V10 experimental geometry. Frozen V8 context and V5 reference. No anatomical validation."
    )
    sc["V10_mix"] = 1.0
    sc.id_properties_ui("V10_mix").update(
        min=0.0, max=1.0, description="0 = V8, 1 = V10. Use MR Review to switch."
    )
    create_keys(sc, end, fields, panel)
    residual = slices(sc, rows, end)
    panel.update(sc)
    line_hash = curve_digest(sc)
    print("Section check", residual, "mm", flush=True)
    verify(sc, end, rows)
    bpy.data.texts["mr_review8.py"].name = "mr_review10.py"
    docs["mr_review10.py"] = script
    docs["START HERE"] = """SPINE LAB    /    V10    /    PRIVATE REVIEW

V10 opens at the candidate endpoint. V8 is the unchanged Basis.
Run mr_review10.py manually with Alt-P inside the Text Editor.
In Layout use N > MR Review. Click Show V8 or Show V10.
On a changed mesh choose Largest V10 vs V8 move. Inspect a covering plane.
A stationary part shows a message instead of a peak button.
The active outlines switch with the endpoint. Mint V8, lilac V10, optional amber V5.
The V10 motion palette and vertex group show indexed displacement only.
The group is for selection. Never assign it to the relative shape key.
V8 edge evidence, distance to V5 and regional jumps remain baseline data.
These stored fields cannot establish anatomy, tissue identity or clinical findings.
The geometry audit compares the selected mesh with V8. Use a separate copy for edits.
Only endpoints have computed outlines. The midpoint is a numerical collision check.
Shape keys are driven by V10_mix. Keep the inspected keys and drivers intact.
The V8 field guides, prompts and skills remain available. T1 additions are in the browser.
The Methods text blocks contain Blender and MRI techniques plus review prompts.
Context fragments have limited coverage. Keep the scene and images private.

""" + "".join(f"{i:02} · {r['name']} · slice {r['k']}\n" for i, r in enumerate(rows, 1))
    for name in ("mr_review10.py", "START HERE", *methods()):
        block = bpy.data.texts.get(name) or bpy.data.texts.new(name)
        block.clear()
        block.write(docs[name])
        block.use_module = False
        block.use_fake_user = True
    with tempfile.TemporaryDirectory(dir="temp") as temp:
        path = Path(temp).resolve() / DEST.name
        bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True, relative_remap=False)
        bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=True, use_scripts=False)
        sc = bpy.context.scene
        if sc["V10_mix"] != 1.0 or sc["MR_review_build"] != 10 or curve_digest(sc) != line_hash:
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
            changed_parts=sc["V10_changed"],
            unchanged_targets=sorted(name for name, d in fields.items() if not d.any()),
            max_motion_mm=sc["V10_scale"],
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
