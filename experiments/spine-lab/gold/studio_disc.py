"""Illustrative cutaways. Keep helpers out of the evaluated reference geometry."""

import hashlib

import bmesh
import bpy
import numpy as np
from mathutils import Vector
from studio12 import material
from studio13 import drive, set_control, world
from studio_neural import add_gate


def notes(text, gold):
    if gold.get("edition") != "GOLD 03":
        return text
    return (
        text.replace("GOLD 02", "GOLD 03").replace("GOLD 01", "GOLD 02")
        + """
Disc_view 1   Isolate GOLD 03 cutaways. Set Model_view and Neural_view to 0.
Look from +X in Material Preview. Each disc is bisected at its own centre.
Pale centres and darker rims are a continuous geometry-based illustration,
shared with the virtual scanner's weighting model. They do not identify
tissue, hydration or disease. Reset Disc_view to 0 to see full surfaces.
"""
    )


def section_material(key, weight):
    h, w = weight.shape
    image = bpy.data.images.new("Illustration · " + key, width=w, height=h, alpha=True)
    image.colorspace_settings.name = "Non-Color"
    rgba = np.ones((h, w, 4), "f")
    rim = np.array([0.43, 0.20, 0.085])
    core = np.array([0.94, 0.82, 0.59])
    rgba[:, :, :3] = rim + (core - rim) * weight[:, :, None]
    image.pixels.foreach_set(rgba.ravel())
    image.update()
    image.pack()
    mat = material("Illustrated transition · " + key)
    tex = mat.node_tree.nodes.new("ShaderNodeTexImage")
    tex.image = image
    tex.extension = "EXTEND"
    shader = mat.node_tree.nodes["Principled BSDF"]
    mat.node_tree.links.new(tex.outputs["Color"], shader.inputs["Base Color"])
    mat.diffuse_color = (*core, 1.0)
    return mat, image


def bisect(me, plane, weight):
    centre, y, z, pitch = plane
    h, w = weight.shape
    bm = bmesh.new()
    bm.from_mesh(me)
    try:
        # Clip in mm for numerical stability on densely triangulated edges.
        for v in bm.verts:
            v.co *= 1000
        bmesh.ops.bisect_plane(
            bm,
            geom=[*bm.verts, *bm.edges, *bm.faces],
            plane_co=(centre, 0, 0),
            plane_no=(1, 0, 0),
            clear_outer=True,
            dist=1e-5,
        )
        edge = [e for e in bm.edges if e.is_boundary]
        caps = bmesh.ops.holes_fill(bm, edges=edge)["faces"]
        if not caps or any(not e.is_manifold for e in bm.edges):
            raise ValueError("Open cutaway")
        for face in caps:
            face.material_index = 1
            face.smooth = False
        bmesh.ops.triangulate(bm, faces=caps)
        bm.normal_update()
        uv = bm.loops.layers.uv.verify()
        for f in bm.faces:
            if f.material_index == 1:
                if f.normal.x < 0.99:
                    raise ValueError("Cap orientation")
                for loop in f.loops:
                    p = loop.vert.co
                    loop[uv].uv = ((p.y - y) / (pitch * w), (p.z - z) / (pitch * h))
        for v in bm.verts:
            v.co /= 1000
        bm.to_mesh(me)
        me.update()
    finally:
        bm.free()


def create(scene, layer, gold, hashes):
    with np.load("sections.npz", allow_pickle=False) as fields:
        if fields["assembly"].item() != gold["assembly"]:
            raise ValueError("Stale cap illustration")
        for ob in list(scene.objects):
            if "Part" not in ob or ob["Version"] != "GOLD 03":
                continue
            add_gate(scene, ob, "Disc_view", "cutaway", " or (cutaway == 1 and focus == 0)")
            if ob["kind"] != "disc":
                continue
            k = ob["Part"]
            me = ob.data.copy()
            helper = bpy.data.objects.new("Sagittal illustration · " + k, me)
            layer.objects.link(helper)
            helper.matrix_world = ob.matrix_world.copy()
            mat, image = section_material(k, fields[k])
            me.materials.append(mat)
            bisect(me, fields[k + "_plane"], fields[k])
            helper["Illustration"] = k
            helper["Section_SHA256"] = hashes["sections.npz"]
            helper["Gradient_SHA256"] = hashlib.sha256(image.packed_file.data).hexdigest()
            helper["Scope"] = "Geometry-derived weighting only. Tissue boundaries unknown."
            for prop in ("hide_viewport", "hide_render"):
                drive(scene, helper, prop, "Disc_view", "setting == 0")
            add_gate(scene, helper, "Neural_view", "focus", " or focus != 0")
            add_gate(scene, helper, "Model_view", "model", " or model != 0")


def check(scene, hashes):
    helpers = [ob for ob in scene.objects if "Illustration" in ob]
    expected = {o["Part"] for o in scene.objects if "Part" in o and o.get("kind") == "disc"}
    if not expected or sorted(o["Illustration"] for o in helpers) != sorted(expected):
        raise ValueError("Incomplete cutaway set")
    for mode, focus, cut in ((0, 0, 0), (0, 0, 1), (1, 0, 1), (0, 1, 1), (0, 2, 1), (0, 0, 0)):
        set_control(scene, "Model_view", mode)
        set_control(scene, "Neural_view", focus)
        set_control(scene, "Disc_view", cut)
        show = bool(cut and mode == focus == 0)
        if any(o.visible_get() != show or o.hide_render == show for o in helpers):
            raise ValueError("Cutaway visibility mismatch")
        if show and any(o.visible_get() or not o.hide_render for o in scene.objects if "Part" in o):
            raise ValueError("Display and reference mixed")
    counts = {}
    with np.load("sections.npz", allow_pickle=False) as fields:
        for ob in helpers:
            k = ob["Illustration"]
            me = ob.data
            image = next(n.image for n in me.materials[1].node_tree.nodes if n.type == "TEX_IMAGE")
            if (
                ob["Section_SHA256"] != hashes["sections.npz"]
                or hashlib.sha256(image.packed_file.data).hexdigest() != ob["Gradient_SHA256"]
            ):
                raise ValueError("Unbound cap texture")
            x = fields[k + "_plane"][0]
            cap = [f for f in me.polygons if f.material_index == 1]
            if (
                not cap
                or max(abs(1000 * me.vertices[i].co.x - x) for f in cap for i in f.vertices)
                > 0.0002
            ):
                raise ValueError("Missing or misplaced cap")
            counts[k] = len(cap)
    return {"passed": True, "caps": counts}


def portrait(scene, report):
    if not report["sections"]["passed"]:
        raise ValueError("Unverified cutaway layer")
    deps = set_control(scene, "Disc_view", 1)
    shown = [o for o in scene.objects if "Illustration" in o]
    # Detail view of the three lowest centres. Only this unsaved render session is reframed.
    shown.sort(key=lambda o: world(o, deps)[:, 2].mean())
    for ob in shown[3:]:
        ob.driver_remove("hide_render")
        ob.hide_render = True
    camera = scene.camera
    axis = Vector((1, -0.32, 0.33)).normalized()
    rotation = (-axis).to_track_quat("-Z", "Y")
    local = np.vstack([world(o, deps) for o in shown[:3]]) / 1000 @ np.asarray(rotation.to_matrix())
    centre = rotation @ Vector((local.min(0) + local.max(0)) / 2)
    extent = np.ptp(local, axis=0)
    scene.render.resolution_x, scene.render.resolution_y = 920, 1440
    camera.data.ortho_scale = float(max(extent[0] * 1440 / 920, extent[1]) * 1.10)
    camera.location = centre + axis * 0.8
    camera.rotation_euler = rotation.to_euler()
    scene.cycles.samples = 32
