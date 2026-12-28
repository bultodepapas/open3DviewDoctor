"""Offline layered scene with native, voxel-centred slice atlases and individually inspectable planes."""

import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix

LAB = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(LAB / "transfer10"), str(LAB / "v6")]
from render import compose
from validate_scene import arrays, geometry, sha, world

from studio import add_card, checked, drive, inspect_cards, layout, material, set_control

START = """V12   /   Anatomy and MRI

Keep this file private. The objects are estimates from partial images.
The scene opens with every anatomical layer visible. Use the Outliner eyes
to peel back layers. Enable the Outliner filter for selection if desired.
Disc junctions are geometric explanations of gaps, not measured cartilage.
The outer surface is a partial skin-location estimate. Fat and muscle
coverage is limited to the working field. A cut face can be artificial.
Read each object's custom properties for provenance and scope.

Scene Properties > Custom Properties
MR_card   0 hides all images. Choose a linked plane from the index below.
          Use Solid shading with Texture colour to see the image.
MR_volume 0 hides both intensity stacks. Choose one and switch to Rendered
          shading. Hide anatomy collections for an unobstructed view.
          These slabs store windowed signal on the original voxel lattice.
          Intensity and opacity are display choices. Empty intervals remain
          empty. No tissue density or clinical finding is implied.
Additional excluded images are packed for the Image Editor under Unlinked.
They have no position in the common scene. No scripts need to be enabled.

"""


def seal(path):
    with Path(str(path) + ".sha256").open("x") as stream:
        stream.write(sha(path) + "\n")


def store(name, data):
    with Path(name).open("x") as f:
        json.dump(data, f, indent=2, allow_nan=False)
    seal(name)


def image(path):
    checked(path)
    img = bpy.data.images.load(str(Path(path).resolve()), check_existing=False)
    img.pack()
    img.filepath = "//" + path
    return img


def atlas_material(name, info):
    """Sample the acquisition slab, leaving inter-slice gaps clear. No oblique resampling."""
    mat = material(name)
    tree = mat.node_tree
    tree.nodes.clear()

    def node(kind, x, y):
        block = tree.nodes.new("ShaderNode" + kind)
        block.location = (x, y)
        return block

    def assign(socket, value):
        if isinstance(value, (float, int)):
            socket.default_value = value
        else:
            tree.links.new(value, socket)

    def calc(op, a, b, x, y):
        m = node("Math", x, y)
        m.operation = op
        assign(m.inputs[0], a)
        assign(m.inputs[1], b)
        return m.outputs[0]

    uv = node("TexCoord", -1850, 200)
    split = node("SeparateXYZ", -1660, 200)
    assign(split.inputs[0], uv.outputs["Generated"])
    sx, sy, sz = split.outputs
    n = info["size"][-1]
    cols, rows = info["tiles"]
    z = calc("MULTIPLY", sz, n, -1470, 0)
    whole = calc("FLOOR", z, 0, -1280, 0)
    index = calc("MINIMUM", whole, n - 1, -1090, 0)
    col = calc("MODULO", index, cols, -900, 290)
    row = calc("FLOOR", calc("DIVIDE", index, cols, -900, -15), 0, -710, -15)
    u = calc("DIVIDE", calc("ADD", col, sx, -520, 340), cols, -330, 340)
    v = calc("DIVIDE", calc("ADD", row, sy, -520, 80), rows, -330, 80)
    v = calc("SUBTRACT", 1, v, -145, 80)
    at = node("CombineXYZ", 45, 300)
    assign(at.inputs[0], u)
    assign(at.inputs[1], v)
    texture = node("TexImage", 240, 300)
    texture.image = image(info["file"])
    texture.image.colorspace_settings.name = "Non-Color"
    texture.extension = "CLIP"
    texture.interpolation = "Closest"
    assign(texture.inputs[0], at.outputs[0])
    frac = calc("FRACT", z, 0, -1080, -350)
    distance = calc("ABSOLUTE", calc("SUBTRACT", frac, 0.5, -890, -350), 0, -690, -350)
    in_slab = calc("LESS_THAN", distance, info["fraction"] / 2, -480, -350)
    intensity = calc("POWER", texture.outputs["Color"], 1.5, 575, 300)
    weight = calc("MULTIPLY", intensity, in_slab, 770, 90)
    density = calc("MULTIPLY", weight, 9, 960, 220)
    emission = calc("MULTIPLY", weight, 13, 960, -60)
    vol = node("VolumePrincipled", 1160, 240)
    # Keep the surface studio lights from scattering through the acquisition box.
    vol.inputs["Color"].default_value = (0, 0, 0, 1)
    vol.inputs["Emission Color"].default_value = (0.75, 0.91, 1, 1)
    assign(vol.inputs["Density"], density)
    assign(vol.inputs["Emission Strength"], emission)
    out = node("OutputMaterial", 1500, 200)
    assign(out.inputs["Volume"], vol.outputs[0])
    return mat


def corners(info):
    a = np.asarray(info["matrix"])
    m = np.eye(4)
    m[:3, :3] = (a[:3, :3] @ np.diag(info["size"])) / 1000
    m[:3, 3] = (a[:3, 3] - 0.5 * a[:3, :3].sum(1)) / 1000
    return m


def volume_object(scene, layer, index, key, info):
    name = f"Signal {index} · {key}"
    me = bpy.data.meshes.new(name)
    me.from_pydata(
        [(x, y, z) for z in range(2) for y in range(2) for x in range(2)],
        [],
        [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (1, 3, 7, 5), (3, 2, 6, 7), (2, 0, 4, 6)],
    )
    me.materials.append(atlas_material(name, info))
    ob = bpy.data.objects.new(name, me)
    layer.objects.link(ob)
    ob.matrix_world = Matrix(corners(info).tolist())
    ob.display_type = "WIRE"
    ob["Atlas"] = key
    ob.hide_select = True
    for field in ("hide_render", "hide_viewport"):
        drive(scene, ob, field, "MR_volume", f"setting != {index}")


def anatomy(layer, key, meta, pair):
    points, faces = pair
    me = bpy.data.meshes.new(key)
    me.from_pydata((points / 1000.0).tolist(), [], faces.tolist(), shade_flat=False)
    me.update()
    if me.validate():
        raise ValueError("Geometry changed: " + key)
    ob = bpy.data.objects.new(key, me)
    layer.objects.link(ob)
    for name in ["label", "layer", "kind", "origin", "clipped", "open", "scope"]:
        if name in meta:
            ob[name] = meta[name]
    ob["Part"] = key
    c = np.array(meta["color"])
    rgb = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    mat = material(meta["label"])
    mat.diffuse_color = (*rgb, 1.0)
    bs = mat.node_tree.nodes.get("Principled BSDF")
    bs.inputs["Base Color"].default_value = (*rgb, 1.0)
    bs.inputs["Roughness"].default_value = 0.59
    me.materials.append(mat)


def build(guide, parts, volumes, cards, hashes):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.name = "V12 · Layered study"
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1
    scene.unit_settings.length_unit = "MILLIMETERS"
    labels = guide["parts"]
    collections = {}
    for i, name in enumerate(sorted({v["layer"] for v in labels.values()}), 1):
        group = bpy.data.collections.new(f"{i:02} · {name}")
        scene.collection.children.link(group)
        collections[name] = group
    for k, d in labels.items():
        anatomy(collections[d["layer"]], k, d, parts[k])
    scene["MR_card"] = 0
    scene.id_properties_ui("MR_card").update(
        min=0, max=len(guide["cards"]), description="Original plane number · 0 hides all"
    )
    layer = bpy.data.collections.new("MRI · Registered slices")
    scene.collection.children.link(layer)
    notes = START
    for i, row in enumerate(guide["cards"], 1):
        add_card(scene, layer, i, row)
        notes += f"{i:03}   {row['label']}\n"
    for row in cards:
        if row["accepted"]:
            continue
        img = image(row["file"])
        img.use_fake_user = True
        img.name = "Unlinked · " + row["label"]
        img["raw_png"] = row["file"]
    layer = bpy.data.collections.new("MRI · Native intensity stacks")
    scene.collection.children.link(layer)
    scene["MR_volume"] = 0
    scene.id_properties_ui("MR_volume").update(
        min=0, max=len(volumes), description="Render an MRI stack · see START HERE"
    )
    for i, (key, vol) in enumerate(volumes.items(), 1):
        volume_object(scene, layer, i, key, vol)
        notes += f"\nVolume {i} · {key}"
    notes += "\n\nSurface estimates\n"
    for k, d in labels.items():
        notes += f"{k} · {d['label']} · {d['scope']}\n"
    text = bpy.data.texts.new("START HERE")
    text.write(notes)
    text.use_fake_user = True
    layout(scene, {k: (v, v, f) for k, (v, f) in parts.items()})
    compose(scene, np.vstack([v for v, _ in parts.values()]) / 1000, False)
    for ob in scene.objects:
        if ob.type in ("LIGHT", "CAMERA"):
            ob.hide_set(True)
    scene.cycles.samples = 10
    scene.cycles.volume_step_rate = 0.25
    scene.update_tag()
    bpy.context.view_layer.update()
    with tempfile.TemporaryDirectory(dir=os.environ["TMPDIR"]) as tmp:
        path = Path(tmp) / "anatomia.blend"
        bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True, relative_remap=False)
        bpy.ops.wm.open_mainfile(filepath=str(path), use_scripts=False)
        sc = bpy.context.scene
        if sc["MR_card"] or sc["MR_volume"] or bpy.data.texts["START HERE"].as_string() != notes:
            raise ValueError("Scene mismatch")
        error = inspect_cards(sc, guide["cards"], hashes)
        unlinked = {
            im["raw_png"]: hashlib.sha256(im.packed_file.data).hexdigest()
            for im in bpy.data.images
            if "raw_png" in im
        }
        if {r["file"]: hashes[r["file"]] for r in cards if not r["accepted"]} != unlinked:
            raise ValueError("Missing unlinked image")
        atlas = {}
        for i, (key, info) in enumerate(volumes.items(), 1):
            deps = set_control(sc, "MR_volume", i)
            visible = [
                ob for ob in sc.objects if "Atlas" in ob and ob.visible_get() and not ob.hide_render
            ]
            if len(visible) != 1 or visible[0]["Atlas"] != key:
                raise ValueError("Volume control")
            obj = visible[0]
            tex = next(n for n in obj.data.materials[0].node_tree.nodes if n.type == "TEX_IMAGE")
            if hashlib.sha256(tex.image.packed_file.data).hexdigest() != info["hash"]:
                raise ValueError("Atlas data")
            mat = corners(info)
            want = np.asarray([v.co[:] for v in obj.data.vertices]) @ mat[:3, :3].T + mat[:3, 3]
            err = float(np.linalg.norm(world(obj, deps) - 1000 * want, axis=1).max())
            if err > 0.0002:
                raise ValueError(f"Volume transform {err}")
            atlas[key] = err
        deps = set_control(sc, "MR_volume", 0)
        realized = {}
        errors = {}
        for ob in sc.objects:
            if "Part" not in ob:
                continue
            k = ob["Part"]
            v, f = parts[k]
            faces = np.empty(f.shape, "i")
            ob.evaluated_get(deps).data.loops.foreach_get("vertex_index", faces.ravel())
            p = world(ob, deps)
            err = float(np.linalg.norm(p - v, axis=1).max())
            if (
                not np.isfinite(err)
                or err > 0.0002
                or not np.array_equal(faces, f)
                or not ob.visible_get()
            ):
                raise ValueError(f"Mesh mismatch {k} {err}")
            errors[k] = err
            realized[k] = (p, faces)
        if realized.keys() != parts.keys():
            raise ValueError("Surface inventory")
        print("Checking intersections after reopening", len(parts), flush=True)
        contacts = geometry(realized)
        if not contacts["passed"]:
            raise ValueError(
                f"Review crossings {contacts['between']} "
                + str([k for k, v in contacts["self"].items() if v])
            )
        if any(sha(k) != v for k, v in hashes.items()):
            raise ValueError("Input changed")
        os.link(path, "anatomia.blend")
        seal("anatomia.blend")
        store(
            "reopened.json",
            {
                "hash": sha(path),
                "parts": len(parts),
                "errors_mm": errors,
                "planes": len(guide["cards"]),
                "unlinked": len(unlinked),
                "stack_errors_mm": atlas,
                "card_max_mm": error,
                "intersections": contacts,
                "inputs": hashes,
            },
        )


def render(mode):
    checked("anatomia.blend")
    if sha("anatomia.blend") != json.loads(Path("reopened.json").read_text())["hash"]:
        raise ValueError("Wrong scene")
    checked("reopened.json")
    bpy.ops.wm.open_mainfile(filepath=str(Path("anatomia.blend").resolve()), use_scripts=False)
    sc = bpy.context.scene
    filename = "portrait.png"
    if mode == "volume":
        for ob in sc.objects:
            if "Part" in ob:
                ob.hide_render = True
        target = min(2, sc.id_properties_ui("MR_volume").as_dict()["max"])
        if not target:
            raise ValueError("No volume to preview")
        set_control(sc, "MR_volume", target)
        ob = next(o for o in sc.objects if "Atlas" in o and not o.hide_render)
        from mathutils import Vector

        centre = ob.matrix_world @ Vector((0.5, 0.5, 0.5))
        axis = ob.matrix_world.col[2].xyz.normalized()
        sc.camera.location = centre - 0.8 * axis
        sc.camera.rotation_euler = axis.to_track_quat("-Z", "Y").to_euler()
        sc.camera.data.ortho_scale = 1.04 * max(ob.dimensions)
        sc.render.resolution_x = sc.render.resolution_y = 660
        sc.render.film_transparent = False
        sc.world.color = (0.003, 0.006, 0.011)
        sc.cycles.samples = 8
        filename = "signal.png"
    with tempfile.TemporaryDirectory(dir=os.environ["TMPDIR"]) as td:
        path = Path(td) / filename
        sc.render.filepath = str(path)
        bpy.ops.render.render(write_still=True)
        os.link(path, filename)
        seal(filename)


def main(mode):
    if mode in ("render", "volume"):
        return render(mode)
    parts = arrays("assembly.npz")
    if mode == "check":
        check = geometry(parts)
        store("crossings.json", check)
        print("Between", check["between"], "self", [k for k, v in check["self"].items() if v])
        return

    def load(name):
        checked(name)
        return json.loads(Path(name).read_text())

    guide, volumes, cards = [load(n + ".json") for n in ("guide", "volumes", "cards")]
    names = [
        "guide.json",
        "cards.json",
        "volumes.json",
        "assembly.npz",
        *[c["file"] for c in cards],
        *[v["file"] for v in volumes.values()],
    ]
    hashes = {s: checked(s) for s in names}
    if hashes["assembly.npz"] != guide["assembly"]:
        raise ValueError("Wrong mesh version")
    build(guide, parts, volumes, cards, hashes)


if __name__ == "__main__":
    main(sys.argv[1])
