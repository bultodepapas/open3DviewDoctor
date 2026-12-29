"""Build and round-trip a private image-led comparison in offline Blender."""

import json
import os
import sys
import tempfile
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "gold"))
import studio_gold as studio

# isort: split
import plate04 as plate
from limits04 import Limits, segments
from studio12 import material
from studio13 import anatomy, arrays, checked, drive, seal, set_control, sha, store, world
from studio_neural import add_gate

NOTES = """GOLD 04   /   LUMBAR REVIEW   /   Private illustration

Use the image as the reference. Nothing in this scene identifies a root,
its size, continuity, attachment, side, compression or clearance.
No scripts are needed. Do not enable automatic execution.

SCENE PROPERTIES  >  CUSTOM PROPERTIES
Model_view  0 Current surface estimate   1 Earlier GOLD 03 surfaces
MR_card     0 Free assembly   1 onwards: native MRI with actual mesh sections
            Use camera view (Numpad 0) or Render Image (F12).
Section_view  0 Clean MRI   1 Current outlines   2 Include earlier disc outline
             Section lines are only available with Model_view 0.
Signal_view  0 Off   1 Local contrast regions, no tissue labels
             Amber indicates overlapping contrast in native slabs.
             Shapes and endpoints are products of thresholding.
Region       In the assembly, show one unassigned patch at a time.
             On a card all intersected patches are available together.
Neural_view  0 Assembly   1 Partial central space proxy with cord
Mark_view    0 Off   1 Recurrent contrast   2 Also local low responses
             On native axial T2 cards only, Section_view 1 or 2.
             Cyan loops are intensity features. They can be artefacts.
             The central proxy caps only mark coverage limits.
Show_context  0 Spine   1 Incomplete and cropped surrounding structures
MR_volume   0 Off    1 or 2 Signal stacks in Rendered shading
The blue central surface is partial. It does not delimit an entire canal.
The skin and fat layers are open sheets. Some surfaces stop at the imaging
field. Slate marks crop zones and unresolved central endpoints.
The posterior disc margin is uncertain. Compare source images with
outlines both on and off. The acquisition has thickness, the lines do not.

PLANE INDEX
"""
COLORS = {
    "Disc": (0.12, 0.98, 0.72),
    "Bone": (0.84, 0.44, 1.0),
    "Signal": (1.0, 0.58, 0.08),
    "Space": (0.08, 0.75, 1.0),
    "Cord": (1.0, 0.43, 0.38),
    "Prior": (1.0, 0.32, 0.42),
}


def read(name):
    checked(name)
    return json.loads(Path(name).read_bytes())


def sections(scene, rows, cards, limits):
    group = studio.group(scene.collection, "08 · Native plane sections")
    plate.position(scene, studio.group(scene.collection, "09 · Slice camera targets"), cards)
    mats = {}
    COLORS.update(Limit=(0.24, 0.35, 0.53), Repeat=(0.01, 0.88, 1.0), Local=(0.2, 0.98, 0.98))
    for k, col in COLORS.items():
        mat = material("Cut · " + k)
        mat.diffuse_color = (*col, 1.0)
        bs = mat.node_tree.nodes["Principled BSDF"]
        bs.inputs["Base Color"].default_value = (0.0, 0.0, 0.0, 1.0)
        bs.inputs["Emission Color"].default_value = mat.diffuse_color
        bs.inputs["Emission Strength"].default_value = 1.0
        mats[k] = mat
    for row, card in zip(rows, cards, strict=True):
        i = row["n"]
        if row["series"] != card["series"] or row["slice"] != card["slice"]:
            raise ValueError("Index mismatch")
        mat = np.asarray(card["matrix"])
        for k, v in row["groups"].pop("Marks", {}).items():
            row["groups"][k.title()] = {k: v}
        for groupname, parts in row["groups"].items():
            data = bpy.data.curves.new(groupname, "CURVE")
            data.dimensions = "3D"
            data.bevel_depth = 0.00013 if groupname != "Prior" else 0.00009
            data.bevel_resolution = 1
            data.materials.append(mats[groupname])
            data.materials.append(mats["Limit"])
            for name, lines in parts.items():
                for line in lines:
                    points = np.asarray(line) @ mat[:3, :2].T + mat[:3, 3]
                    for clipped, pts, loop in segments(points, limits.mask(name, points)):
                        s = data.splines.new("POLY")
                        s.points.add(len(pts) - 1)
                        s.points.foreach_set(
                            "co", np.c_[pts * 0.001, np.ones(len(pts))].astype("f").ravel()
                        )
                        s.use_cyclic_u = loop
                        s.material_index = int(clipped)
            ob = bpy.data.objects.new(f"Cut {i:03} / " + groupname, data)
            group.objects.link(ob)
            ob["Cut"] = i
            ob["Group"] = groupname
            ob["Meaning"] = "Image-plane intersections only"
            if groupname in ("Local", "Repeat"):
                ob["Meaning"] = "Native contrast only, possible artefact"
            ob.show_in_front = ob.hide_select = True
            ob.visible_shadow = False
            ob.color = (*COLORS[groupname], 1.0)
            for prop in ("hide_viewport", "hide_render"):
                drive(scene, ob, prop, "MR_card", f"setting != {i}")
            if groupname in ("Repeat", "Local"):
                add_gate(
                    scene,
                    ob,
                    "Mark_view",
                    "marks",
                    " or marks < " + ("1" if groupname == "Repeat" else "2"),
                )
            add_gate(
                scene,
                ob,
                "Section_view",
                "lines",
                " or lines < " + ("2" if groupname == "Prior" else "1"),
            )
            add_gate(scene, ob, "Model_view", "model", " or model != 0")
            if groupname == "Signal":
                add_gate(scene, ob, "Signal_view", "signal", " or signal == 0")


def rebuild(scene, versions=("GOLD 04", "GOLD 03"), notes=NOTES, prior="disc"):
    current, previous = versions
    pack = read("planes.json")
    for key, file in [
        ("parent", "parent.blend"),
        ("local", "local.npz"),
        ("gold", "gold.npz"),
        ("guide", "guide.json"),
        ("review", "support.json"),
    ]:
        if pack[key] != checked(file):
            raise ValueError(file)
    guide = read("guide.json")
    cards = guide["cards"]
    new = arrays("gold.npz")
    old = arrays("parent.npz")
    focus = arrays("local.npz")
    support = read("support.json")["patches"]
    scene.name = current + " · Image review"
    scene["Status"] = "Illustration · incomplete coverage, no continuous root trajectories"
    scene["Review_SHA256"] = checked("planes.json")
    studio.control(scene, "Section_view", 2, f"0 Clean | 1 Slice lines | 2 Add prior {prior} line")
    studio.control(scene, "Signal_view", 1, "Local contrast only, no tissue labels")
    scene["Region"] = 1
    scene.id_properties_ui("Region").update(
        min=1,
        max=len(focus),
        description="Single unassigned patch for the 3D assembly. Signal_view must be on",
    )
    scene.id_properties_ui("Model_view").update(description=f"0 {current} | 1 {previous}")
    scene.id_properties_ui("Show_context").update(
        description="Partial context only. Cropped surfaces and open sheets"
    )
    studio.control(
        scene,
        "Mark_view",
        2,
        "On axial T2 sections only. 0 Off | 1 Repeated contrast | 2 Add single-slice responses",
    )
    scene.id_properties_ui("Neural_view").update(
        max=1, description="0 Assembly | 1 Partial central proxy and cord"
    )
    scene.id_properties_ui("Disc_view").update(
        max=0, description="Retired illustration control. Use Section_view on an MR card"
    )
    for layer in list(bpy.data.collections):
        if "GOLD 03" in layer.name:
            layer.name = layer.name.replace("GOLD 03", current)
    for layer in list(bpy.data.collections):
        if "GOLD 02" in layer.name:
            layer.name = layer.name.replace("GOLD 02", previous)
    for ob in list(scene.objects):
        if "Illustration" in ob or "Review_card" in ob:
            bpy.data.objects.remove(ob, do_unlink=True)
    limits = Limits(cards, new)
    crop = material("Extent / approximate coverage only")
    crop.diffuse_color = (0.19, 0.31, 0.44, 1.0)
    crop.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = crop.diffuse_color
    for ver, version, parts, src in [
        ("GOLD 03", current, new, "gold.npz"),
        ("GOLD 02", previous, old, "parent.npz"),
    ]:
        for ob in list(scene.objects):
            if "Part" not in ob or ob.get("Version") != ver:
                continue
            k = ob["Part"]
            v, f = parts[k]
            me = ob.data
            if (
                len(me.vertices) != len(v)
                or len(me.polygons) != len(f)
                or k.startswith("iliopsoas")
            ):
                me.clear_geometry()
                me.from_pydata((v * 0.001).tolist(), [], f.tolist(), shade_flat=False)
                if me.validate():
                    raise ValueError("Invalid surface")
            else:
                me.vertices.foreach_set("co", (v * 0.001).astype("f").ravel())
            masked = limits.mask(k, v)[f].sum(1) >= 2
            if masked.any():
                slot = len(me.materials)
                me.materials.append(crop)
                me.polygons.foreach_set("material_index", np.where(masked, slot, 0).astype("i"))
                ob["Extent"] = "Slate areas indicate display limits, including unresolved endpoints"
            me.update()
            ob["Version"] = version
            ob["Mesh_archive_SHA256"] = checked(src)
            ob["Status"] = "Display estimate only"
            note = "Surface estimate, incomplete posterior detail"
            if k == "spinal_canal":
                note = "Partial central proxy. Ends mark coverage limits only"
            elif k == "spinal_cord":
                note = "Partial cord, unresolved ends"
            elif k.startswith("intervertebral_disc"):
                note = "Estimated rim, compare the transition on native slices"
            elif not k.startswith("vertebrae") and k != "sacrum":
                note = "Cropped context / partial" if not ob.get("open") else "Open sheet / partial"
            ob["Review"] = note
            ob["scope"] = note
            ob.name = (
                version
                + " · "
                + k
                + (
                    " · proxy"
                    if k == "spinal_canal"
                    else " · partial"
                    if "partial" in note.lower()
                    else ""
                )
            )
            for curve in ob.animation_data.drivers:
                d = curve.driver
                d.expression = d.expression.replace("focus != 0", "focus == 1").replace(
                    " or focus == 2", ""
                )
            add_gate(scene, ob, "MR_card", "slice_id", " or slice_id != 0")
    group = studio.group(scene.collection, "07 · Local contrast / unassigned")
    for number, (key, mesh) in enumerate(focus.items(), 1):
        name = f"{number:02} · Unassigned · " + key
        anatomy(group, name, {"color": COLORS["Signal"], "label": name}, mesh)
        ob = group.objects[name]
        del ob["Part"]
        ob["Signal"] = key
        ob["Index"] = number
        ob["Status"] = "Candidate signal overlap. Identity, shape and continuity unknown."
        ob["Planes"] = json.dumps(support[key]["hits"])
        for prop in ("hide_render", "hide_viewport"):
            drive(scene, ob, prop, "Signal_view", "setting == 0")
        add_gate(scene, ob, "Model_view", "version", " or version != 0")
        add_gate(scene, ob, "MR_card", "plane", " or plane != 0")
        add_gate(scene, ob, "Region", "region", f" or region != {number}")
        add_gate(scene, ob, "Neural_view", "focus", " or focus == 1")
    sections(scene, pack["sections"], cards, limits)
    plate.legend(scene, studio.group(scene.collection, "10 · Assembly legend"))
    text = bpy.data.texts["START HERE"]
    text.from_string(
        notes
        + "\n".join(f"{i:03}    {r['label']}" for i, r in enumerate(cards, 1))
        + "\n\nREGION INDEX\n"
        + "\n".join(f"{i:02}   {k}" for i, k in enumerate(focus, 1))
    )
    set_control(scene, "Section_view", 1)
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                s = area.spaces.active
                s.shading.color_type = "TEXTURE"
                s.overlay.show_overlays = False
    return new, old, focus, cards


def verify(scene, models, versions=("GOLD 04", "GOLD 03")):
    new, old, focus, cards = models
    if any(
        scene[k] != 0
        for k in ["MR_card", "Model_view", "Show_context", "Signal_view", "Neural_view"]
    ):
        raise ValueError("Default")
    if any("Guide" in o or "Illustration" in o for o in scene.objects):
        raise ValueError("Stale object")
    errs = {}
    for mode, version, parts in [(0, versions[0], new), (1, versions[1], old)]:
        set_control(scene, "Model_view", mode)
        set_control(scene, "Show_context", 1)
        deps = set_control(scene, "Signal_view", 1)
        objs = {o["Part"]: o for o in scene.objects if o.get("Version") == version and "Part" in o}
        if set(parts) != set(objs):
            raise ValueError("Lost objects")
        for index, key in enumerate(focus, 1):
            set_control(scene, "Region", index)
            cues = {
                o["Signal"]: o
                for o in scene.objects
                if "Signal" in o and (o.visible_get() or not o.hide_render)
            }
            if cues.keys() != (set() if mode else {key}):
                raise ValueError("Wrong cue visibility")
            if not mode:
                ob = cues[key]
                if not ob.visible_get() or ob.hide_render:
                    raise ValueError("Lost region")
                objs[key] = ob
        for k, o in objs.items():
            if k in focus:
                deps = set_control(scene, "Region", o["Index"])
            v, f = (parts if k in parts else focus)[k]
            if not o.visible_get():
                raise ValueError("Invisible " + k)
            verts = world(o, deps)
            mesh = o.evaluated_get(deps).data
            faces = np.empty(f.shape, "i")
            mesh.loops.foreach_get("vertex_index", faces.ravel())
            err = float(np.linalg.norm(verts - v, axis=1).max())
            if err > studio.TOLERANCE_MM or not np.array_equal(f, faces):
                raise ValueError("Bad geometry " + k)
            errs[version + " / " + k] = err
    set_control(scene, "Model_view", 0)
    set_control(scene, "Show_context", 0)
    cut = read("planes.json")["sections"]
    set_control(scene, "MR_volume", 1)
    set_control(scene, "Mark_view", 2)
    for row in cut:
        i = row["n"]
        deps = set_control(scene, "MR_card", i)
        plate.check_frame(scene, deps, cards[i - 1])
        for k, v in row["groups"].pop("Marks", {}).items():
            row["groups"][k.title()] = {k: v}
        visible = [o for o in scene.objects if o.visible_get()]
        if (
            [o["MR_index"] for o in visible if "MR_index" in o] != [i]
            or any("Part" in o or "Signal" in o for o in visible)
            or {o["Group"] for o in visible if "Cut" in o} != set(row["groups"]) - {"Prior"}
            or any("Atlas" in o for o in visible)
        ):
            raise ValueError("Wrong slice " + str(i))
    set_control(scene, "Section_view", 0)
    for row in cut:
        set_control(scene, "MR_card", row["n"])
        if any(o.visible_get() or not o.hide_render for o in scene.objects if "Cut" in o):
            raise ValueError("Not clean")
    return {
        "verified": True,
        "errors": errs,
        "planes": len(cards),
        "signals": len(focus),
        "parts": len(new),
        "pack": checked("planes.json"),
    }


def build(
    filename="gold04.blend",
    versions=("GOLD 04", "GOLD 03"),
    notes=NOTES,
    prior="disc",
    decorate=None,
    extra_check=None,
):
    scene = studio.open_default(Path("parent.blend"))
    inputs = rebuild(scene, versions, notes, prior)
    if decorate is not None:
        decorate(scene, inputs)
    with tempfile.TemporaryDirectory(dir=os.environ["TMPDIR"]) as tmp:
        path = Path(tmp) / filename
        bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True, relative_remap=False)
        bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=True, use_scripts=False)
        info = verify(bpy.context.scene, inputs, versions)
        if extra_check is not None:
            info.update(extra_check(bpy.context.scene))
        info["hash"] = sha(path)
        os.link(path, path.name)
        seal(path.name)
        store("checked.json", info)


def render(mode):
    result = read("checked.json")
    if not result["verified"] or result["hash"] != checked("gold04.blend"):
        raise ValueError("Unchecked scene")
    scene = studio.open_default(Path("gold04.blend"))
    if mode in ("exits", "detail"):
        cards = read("guide.json")["cards"]
        label = "ax4" if mode == "exits" else "source"
        rows = [(i, c) for i, c in enumerate(cards, 1) if c["series"] == label]
        geo = arrays("gold.npz")
        key = "intervertebral_disc_L4_L5" if mode == "exits" else "intervertebral_disc_L5_S1"
        p = geo[key][0].mean(0)
        target = np.r_[p, 1.0]
        if mode == "detail":
            target[0] += 4.0
        index, card = min(rows, key=lambda ic: abs((np.linalg.inv(ic[1]["matrix"]) @ target)[2]))
        set_control(scene, "Section_view", 1 if mode == "exits" else 2)
        set_control(scene, "Mark_view", 2)
        set_control(scene, "Signal_view", 1)
        if mode == "detail":
            p = (p + geo["intervertebral_disc_L4_L5"][0].mean(0)) / 2
        centre = (np.linalg.inv(card["matrix"]) @ np.r_[p, 1.0])[:2]
        if mode == "exits":
            centre[1] += 18 / np.linalg.norm(np.array(card["matrix"])[:3, 1])
        plate.zoom(scene, card, index, centre)
    elif mode == "paths":
        scene.render.resolution_x = 920
        scene.render.resolution_y = 1550
    else:
        raise ValueError("Unknown mode")
    write_render(scene, mode)


def write_render(scene, mode):
    scene.cycles.samples = 10 if mode in ("paths", "posterior", "previous") else 4
    scene.cycles.transparent_max_bounces = 16
    with tempfile.TemporaryDirectory(dir=os.environ["TMPDIR"]) as tmp:
        p = Path(tmp) / (mode + ".png")
        scene.render.filepath = str(p)
        if bpy.ops.render.render(write_still=True) != {"FINISHED"}:
            raise ValueError("Render failed")
        image = bpy.data.images.load(str(p), check_existing=False)
        w, h = scene.render.resolution_x, scene.render.resolution_y
        pix = np.empty(4 * w * h, "f")
        image.pixels.foreach_get(pix)
        if (
            tuple(image.size) != (w, h)
            or not np.isfinite(pix).all()
            or np.count_nonzero(pix[3::4] > 0.9) < w * h * (0.04 if mode == "paths" else 0.98)
            or np.std(pix[0::4]) < 0.02
        ):
            raise ValueError("Empty render")
        bpy.data.images.remove(image)
        os.link(p, p.name)
        seal(p.name)


if __name__ == "__main__":
    if sys.argv[1] == "build":
        build()
    else:
        render(sys.argv[1])
