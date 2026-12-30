"""Blender scene of a Claude Ortho build. Run inside Blender 4.4 or later.

    blender -b -P ortho_blender.py -- BUILD OUT [--context model.glb] [--shots]

The scene uses metres in the patient frame with x to the left, y to the back and
z up, which is where Blender's glTF importer puts the project's models. It holds:

- cut planes that sample the fused volume at their own position. Move or rotate
  one and it shows the estimate there. An orange tint marks the stated deviation.
- every measured plane as an image card in its own place, and a twin of each
  card that shows the fused estimate on the same rectangle.
- the fused volume and its deviation as OpenVDB grids.
- an optional level surface coloured by its positional deviation, and an
  optional earlier model for context.

Gray values are displayed as stored. Nothing here is clinically validated.
"""

import argparse
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

MM = 0.001
LABELS = {
    "source": "sagittal T2",
    "cross": "coronal T2",
    "ax3": "axial T2 a",
    "ax4": "axial T2 b",
    "ax5": "axial T2 c",
}


def collection(name, parent=None):
    c = bpy.data.collections.new(name)
    (parent or bpy.context.scene.collection).children.link(c)
    return c


def image(name, gray, data=False):
    """A packed 8-bit image from an array indexed [row from the bottom, column]."""
    h, w = gray.shape
    img = bpy.data.images.new(name, w, h, alpha=False)
    if data:
        img.colorspace_settings.name = "Non-Color"
    rgba = np.empty((h, w, 4), "f")
    rgba[..., :3] = np.clip(gray, 0, 1)[..., None]
    rgba[..., 3] = 1
    img.pixels.foreach_set(rgba.ravel())
    img.pack()
    return img


def tiles(count, shape):
    cols = int(np.ceil(np.sqrt(count * shape[1] / shape[0])))
    return cols, int(np.ceil(count / cols))


def atlas(volume):
    """All planes along the third axis side by side in one image."""
    ni, nj, nk = volume.shape
    cols, rows = tiles(nk, (ni, nj))
    sheet = np.zeros((rows * nj, cols * ni), "f")
    for k in range(nk):
        r, c = divmod(k, cols)
        sheet[r * nj : (r + 1) * nj, c * ni : (c + 1) * ni] = volume[:, :, k].T
    return sheet


def quad(name, corners, material, into):
    """A rectangle with its origin at its centre and the image corners as UVs."""
    corners = np.asarray(corners, float)
    centre = corners.mean(axis=0)
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata((corners - centre).tolist(), [], [(0, 1, 2, 3)])
    uv = mesh.uv_layers.new()
    for loop, value in zip(uv.data, ((0, 0), (1, 0), (1, 1), (0, 1))):
        loop.uv = value
    mesh.materials.append(material)
    obj = bpy.data.objects.new(name, mesh)
    obj.location = centre
    obj.visible_shadow = False
    into.objects.link(obj)
    return obj


def plane_corners(affine, shape, axis, at):
    """World corners in metres of one lattice plane, pixel edges included."""
    u, v = [a for a in range(3) if a != axis]
    out = []
    for cu, cv in (
        (-0.5, -0.5),
        (shape[u] - 0.5, -0.5),
        (shape[u] - 0.5, shape[v] - 0.5),
        (-0.5, shape[v] - 0.5),
    ):
        index = np.zeros(3)
        index[[u, v, axis]] = cu, cv, at
        out.append((affine[:3, :3] @ index + affine[:3, 3]) * MM)
    return out


def _math(tree, operation, a, b=None):
    node = tree.nodes.new("ShaderNodeMath")
    node.operation = operation
    for socket, value in zip(node.inputs, (a, b)):
        if value is None:
            continue
        if isinstance(value, (int, float)):
            socket.default_value = value
        else:
            tree.links.new(value, socket)
    return node.outputs[0]


def card_material(name, img):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    tree = mat.node_tree
    tree.nodes.clear()
    tex = tree.nodes.new("ShaderNodeTexImage")
    tex.image = img
    tex.extension = "EXTEND"
    glow = tree.nodes.new("ShaderNodeEmission")
    out = tree.nodes.new("ShaderNodeOutputMaterial")
    tree.links.new(tex.outputs["Color"], glow.inputs["Color"])
    tree.links.new(glow.outputs[0], out.inputs["Surface"])
    return mat


def cut_material(name, gray, spread, shape, affine, overlay=0.0):
    """Emission that looks up the fused volume at the shaded point.

    The world position goes to lattice coordinates. The two nearest planes are
    read from the atlas with bilinear filtering and blended, which is trilinear
    interpolation. Outside the lattice the surface is transparent.
    """
    ni, nj, nk = shape
    cols, rows = tiles(nk, (ni, nj))
    to_index = np.linalg.inv(np.diag([MM, MM, MM, 1.0]) @ affine)
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.use_backface_culling = False
    tree = mat.node_tree
    tree.nodes.clear()
    where = tree.nodes.new("ShaderNodeNewGeometry").outputs["Position"]
    index = []
    for row in to_index[:3]:
        dot = tree.nodes.new("ShaderNodeVectorMath")
        dot.operation = "DOT_PRODUCT"
        tree.links.new(where, dot.inputs[0])
        dot.inputs[1].default_value = row[:3].tolist()
        index.append(_math(tree, "ADD", dot.outputs["Value"], float(row[3])))
    inside = None
    for value, n in zip(index, shape):
        for test in (
            _math(tree, "GREATER_THAN", value, -0.5),
            _math(tree, "LESS_THAN", value, n - 0.5),
        ):
            inside = test if inside is None else _math(tree, "MULTIPLY", inside, test)
    # Stay half a pixel inside the tile so that filtering never reads its neighbour.
    fi = _math(
        tree,
        "DIVIDE",
        _math(
            tree,
            "MINIMUM",
            _math(tree, "MAXIMUM", _math(tree, "ADD", index[0], 0.5), 0.5),
            ni - 0.5,
        ),
        ni,
    )
    fj = _math(
        tree,
        "DIVIDE",
        _math(
            tree,
            "MINIMUM",
            _math(tree, "MAXIMUM", _math(tree, "ADD", index[1], 0.5), 0.5),
            nj - 0.5,
        ),
        nj,
    )
    k = _math(tree, "MINIMUM", _math(tree, "MAXIMUM", index[2], 0.0), nk - 1.0)
    k0 = _math(tree, "FLOOR", k)
    blend = _math(tree, "SUBTRACT", k, k0)
    k1 = _math(tree, "MINIMUM", _math(tree, "ADD", k0, 1.0), nk - 1.0)

    def lookups(img):
        values = []
        for plane in (k0, k1):
            row = _math(tree, "FLOOR", _math(tree, "DIVIDE", _math(tree, "ADD", plane, 0.5), cols))
            col = _math(tree, "SUBTRACT", plane, _math(tree, "MULTIPLY", row, cols))
            uv = tree.nodes.new("ShaderNodeCombineXYZ")
            tree.links.new(_math(tree, "DIVIDE", _math(tree, "ADD", col, fi), cols), uv.inputs[0])
            tree.links.new(_math(tree, "DIVIDE", _math(tree, "ADD", row, fj), rows), uv.inputs[1])
            tex = tree.nodes.new("ShaderNodeTexImage")
            tex.image = img
            tex.interpolation = "Linear"
            tex.extension = "EXTEND"
            tree.links.new(uv.outputs[0], tex.inputs["Vector"])
            values.append(tex.outputs["Color"])
        mix = tree.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        tree.links.new(blend, mix.inputs[0])
        tree.links.new(values[0], mix.inputs[6])
        tree.links.new(values[1], mix.inputs[7])
        return mix.outputs[2]

    amount = tree.nodes.new("ShaderNodeValue")
    amount.label = amount.name = "Deviation tint"
    amount.outputs[0].default_value = overlay
    tint = tree.nodes.new("ShaderNodeMix")
    tint.data_type = "RGBA"
    tree.links.new(_math(tree, "MULTIPLY", amount.outputs[0], lookups(spread)), tint.inputs[0])
    tree.links.new(lookups(gray), tint.inputs[6])
    tint.inputs[7].default_value = (1.0, 0.22, 0.02, 1.0)
    glow = tree.nodes.new("ShaderNodeEmission")
    tree.links.new(tint.outputs[2], glow.inputs["Color"])
    clear = tree.nodes.new("ShaderNodeBsdfTransparent")
    both = tree.nodes.new("ShaderNodeMixShader")
    tree.links.new(inside, both.inputs[0])
    tree.links.new(clear.outputs[0], both.inputs[1])
    tree.links.new(glow.outputs[0], both.inputs[2])
    out = tree.nodes.new("ShaderNodeOutputMaterial")
    tree.links.new(both.outputs[0], out.inputs["Surface"])
    return mat


def write_vdb(path, fields, affine):
    import openvdb as vdb

    grids = []
    for name, data in fields.items():
        grid = vdb.FloatGrid()
        grid.copyFromArray(np.ascontiguousarray(data, dtype=np.float32))
        grid.name = name
        grid.transform = vdb.createLinearTransform(np.ascontiguousarray(affine.T).tolist())
        grid.gridClass = vdb.GridClass.FOG_VOLUME
        grids.append(grid)
    vdb.write(str(path), grids=grids)


def fog(name, path, into, strength=200.0, floor=0.7):
    """Bright signal as a glowing haze. For context only: it adds along the line of sight."""
    volume = bpy.data.volumes.new(name)
    volume.filepath = str(path)
    obj = bpy.data.objects.new(name, volume)
    obj.scale = (MM, MM, MM)
    into.objects.link(obj)
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    tree = mat.node_tree
    tree.nodes.clear()
    grid = tree.nodes.new("ShaderNodeAttribute")
    grid.attribute_name = "density"
    level = _math(tree, "MAXIMUM", _math(tree, "SUBTRACT", grid.outputs["Fac"], floor), 0.0)
    level = _math(tree, "MULTIPLY", _math(tree, "MULTIPLY", level, level), strength)
    glow = tree.nodes.new("ShaderNodeEmission")
    tree.links.new(level, glow.inputs["Strength"])
    dim = tree.nodes.new("ShaderNodeVolumeAbsorption")
    # Black absorbs fully, so emission over absorption tends to one in thick bright signal.
    dim.inputs["Color"].default_value = (0, 0, 0, 1)
    tree.links.new(level, dim.inputs["Density"])
    add = tree.nodes.new("ShaderNodeAddShader")
    tree.links.new(glow.outputs[0], add.inputs[0])
    tree.links.new(dim.outputs[0], add.inputs[1])
    out = tree.nodes.new("ShaderNodeOutputMaterial")
    tree.links.new(add.outputs[0], out.inputs["Volume"])
    volume.materials.append(mat)
    return obj


def ramp(value):
    """Pale for small positional deviation, through amber to dark red."""
    stops = np.array([[0.86, 0.84, 0.78], [0.95, 0.62, 0.12], [0.55, 0.05, 0.05]])
    t = np.clip(value, 0, 1)[:, None] * 2
    low = stops[0] + (stops[1] - stops[0]) * np.clip(t, 0, 1)
    return np.where(t <= 1, low, stops[1] + (stops[2] - stops[1]) * np.clip(t - 1, 0, 1))


def surface(name, data, into, cap=2.0):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata((data["points"] * MM).tolist(), [], data["faces"].tolist())
    mesh.shade_smooth()
    colour = mesh.color_attributes.new("deviation", "FLOAT_COLOR", "POINT")
    rgba = np.ones((len(data["points"]), 4), "f")
    rgba[:, :3] = ramp(data["sd_mm"] / cap)
    colour.data.foreach_set("color", rgba.ravel())
    spread = mesh.attributes.new("sd_mm", "FLOAT", "POINT")
    spread.data.foreach_set("value", data["sd_mm"].astype("f"))
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    tree = mat.node_tree
    shader = next(n for n in tree.nodes if n.type == "BSDF_PRINCIPLED")
    attribute = tree.nodes.new("ShaderNodeAttribute")
    attribute.attribute_name = "deviation"
    tree.links.new(attribute.outputs["Color"], shader.inputs["Base Color"])
    shader.inputs["Roughness"].default_value = 0.6
    mesh.materials.append(mat)
    obj = bpy.data.objects.new(name, mesh)
    into.objects.link(obj)
    return obj


def camera(name, centre, direction, size, into, distance=1.0):
    """An orthographic camera that looks along `direction` with z up."""
    cam = bpy.data.cameras.new(name)
    cam.type = "ORTHO"
    cam.ortho_scale = size
    cam.clip_end = 10
    obj = bpy.data.objects.new(name, cam)
    direction = Vector(direction).normalized()
    obj.location = Vector(centre) - direction * distance
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    into.objects.link(obj)
    return obj


def bounds(objects):
    points = np.array([o.matrix_world @ Vector(c) for o in objects for c in o.bound_box])
    return points.min(axis=0), points.max(axis=0)


def build(args):
    root = Path(args.build)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    volume, spread, affine = (np.load(root / f"{k}.npy") for k in ("volume", "sd", "affine"))
    shape = volume.shape
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.name = "Claude Ortho"
    scene.unit_settings.scale_length = 1.0
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 24
    scene.cycles.use_denoising = False
    scene.cycles.transparent_max_bounces = 32
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    world = bpy.data.worlds.new("Dark")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.012, 0.012, 0.014, 1)
    scene.world = world

    gray = image("fused atlas", atlas(volume))
    # The tint runs from the lowest tenth of the stated deviations to nearly the largest.
    none, full = (float(v) for v in np.quantile(spread, [0.1, 0.995]))
    tint = image("deviation atlas", atlas((spread - none) / (full - none)), data=True)
    scene["deviation_without_tint"], scene["deviation_at_full_tint"] = none, full
    plain = cut_material("Fused estimate", gray, tint, shape, affine)
    marked = cut_material("Fused estimate with deviation", gray, tint, shape, affine, overlay=0.85)

    centre_index = (np.array(shape) - 1) / 2
    centre = (affine[:3, :3] @ centre_index + affine[:3, 3]) * MM
    extent = float(np.linalg.norm(affine[:3, :3] @ np.array(shape))) * MM
    parts = {}

    cuts = collection("Fused cut planes")
    names = []
    for axis in range(3):
        normal = affine[:3, axis] / np.linalg.norm(affine[:3, axis])
        names.append(("sagittal", "coronal", "axial")[int(np.argmax(np.abs(normal)))])
    parts["cuts"] = []
    for axis, label in enumerate(names):
        obj = quad(
            f"Cut {label}", plane_corners(affine, shape, axis, centre_index[axis]), plain, cuts
        )
        obj["lattice_axis"] = axis
        parts["cuts"].append(obj)
        # Scrubbing the timeline sweeps each cut through the lattice.
        bpy.context.preferences.edit.keyframe_new_interpolation_type = "LINEAR"
        along = affine[:3, axis] * MM
        for frame, at in ((1, 0), (120, shape[axis] - 1)):
            obj.location = Vector(centre + along * (at - centre_index[axis]))
            obj.keyframe_insert("location", frame=frame)
    scene.frame_start, scene.frame_end = 1, 120
    scene.frame_set(60)

    cards_path = root / "cards.npz"
    parts["measured"], parts["twins"], parts["between"] = {}, {}, None
    if cards_path.exists():
        cards = np.load(cards_path)
        measured = collection("Measured planes")
        twins = collection("Fused estimate on the measured planes")
        keys = [k[: -len("_image")] for k in cards.files if k.endswith("_image")]
        parts["facing"] = {}
        for key in keys:
            label = LABELS.get(key, key.replace("_", " "))
            pixels, place = cards[f"{key}_image"], cards[f"{key}_affine"]
            parts["facing"][key] = place[:3, 2] / np.linalg.norm(place[:3, 2])
            a, b = collection(f"Measured {label}", measured), collection(f"Fused on {label}", twins)
            parts["measured"][key], parts["twins"][key] = [], []
            for plane in range(pixels.shape[2]):
                corners = plane_corners(place, pixels.shape, 2, plane)
                picture = image(f"{label} {plane:02d}", pixels[:, :, plane].T / 255.0)
                parts["measured"][key].append(
                    quad(
                        f"{label} {plane:02d}",
                        corners,
                        card_material(f"{label} {plane:02d}", picture),
                        a,
                    )
                )
                parts["twins"][key].append(quad(f"fused on {label} {plane:02d}", corners, plain, b))
            if key == keys[0]:
                # Halfway between two measured planes: nothing was measured here.
                middle = pixels.shape[2] // 2 + 0.5
                parts["between"] = quad(
                    "fused between two measured planes",
                    plane_corners(place, pixels.shape, 2, middle),
                    plain,
                    b,
                )

    vdb_path = out / "claude-ortho.vdb"
    write_vdb(vdb_path, {"density": np.clip(volume, 0, None), "deviation": spread}, affine)
    haze = collection("Fused volume")
    parts["fog"] = fog("Fused volume", vdb_path, haze)

    parts["surface"] = None
    if (root / "surface.npz").exists():
        parts["surface"] = surface(
            "Level surface", np.load(root / "surface.npz"), collection("Level surface")
        )

    parts["context"] = []
    if args.context:
        before = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=args.context)
        earlier = collection("Earlier model")
        for obj in set(bpy.data.objects) - before:
            for c in obj.users_collection:
                c.objects.unlink(obj)
            earlier.objects.link(obj)
            if obj.type == "MESH":
                parts["context"].append(obj)
        bpy.context.view_layer.update()
        low, high = bounds(parts["context"])
        print("context bounds m", low.round(4), high.round(4))
    corners = (
        np.array(
            [
                affine[:3, :3] @ (np.array(c) * (np.array(shape) - 1)) + affine[:3, 3]
                for c in np.ndindex(2, 2, 2)
            ]
        )
        * MM
    )
    print("lattice bounds m", corners.min(axis=0).round(4), corners.max(axis=0).round(4))

    lights = collection("Lights")
    for name, direction, power in (
        ("Key", (0.5, 0.8, -0.6), 3.0),
        ("Fill", (-0.7, -0.5, -0.3), 1.5),
        ("Back", (0.2, -0.9, -0.2), 2.0),
    ):
        sun = bpy.data.objects.new(name, bpy.data.lights.new(name, "SUN"))
        sun.data.energy = power
        sun.rotation_euler = Vector(direction).to_track_quat("-Z", "Y").to_euler()
        lights.objects.link(sun)

    views = collection("Cameras")
    size = extent * 0.95
    parts["cameras"] = {
        "front": camera("From the front", centre, (0, 1, 0), size, views),
        "back": camera("From the back", centre, (0, -1, 0), size, views),
        "left": camera("From the left", centre, (-1, 0, 0), size, views),
        "right": camera("From the right", centre, (1, 0, 0), size, views),
        "top": camera("From above", centre, (0, 0, -1), size, views),
        "oblique": camera("Oblique", centre, (-0.8, 0.55, -0.3), size, views),
        "oblique back": camera("Oblique from the back", centre, (0.8, -0.55, -0.3), size, views),
    }
    scene.camera = parts["cameras"]["oblique"]
    parts["only"] = args.only
    parts.update(plain=plain, marked=marked, centre=centre, affine=affine, shape=shape, out=out)
    return parts


def render(name, parts, camera_name, visible, size=(1400, 1400), samples=None):
    if parts["only"] and not name.startswith(parts["only"]):
        return
    scene = bpy.context.scene
    keep = set(visible)
    for obj in scene.objects:
        if obj.type in ("MESH", "VOLUME"):
            obj.hide_render = obj not in keep
    scene.camera = parts["cameras"][camera_name]
    scene.render.resolution_x, scene.render.resolution_y = size
    scene.render.filepath = str(parts["out"] / "shots" / f"{name}.png")
    if samples:
        scene.cycles.samples = samples
    bpy.ops.render.render(write_still=True)
    scene.cycles.samples = 24


def nearest(objects, point, normal):
    """The card closest to a point along a direction."""
    return min(objects, key=lambda o: abs((o.location - Vector(point)).dot(Vector(normal))))


def shots(parts):
    """Pictures for checking the scene: each measured plane beside the estimate on it."""
    cuts, centre = parts["cuts"], parts["centre"]
    by_label = {o.name.split()[-1]: o for o in cuts}
    render("cuts-oblique", parts, "oblique", cuts)
    render("cuts-oblique-back", parts, "oblique back", cuts)
    for o in cuts:
        o.data.materials[0] = parts["marked"]
    render("cuts-deviation", parts, "oblique", cuts)
    for label, view in (("sagittal", "left"), ("coronal", "front"), ("axial", "top")):
        if label in by_label:
            render(f"deviation-{label}", parts, view, [by_label[label]])
    for o in cuts:
        o.data.materials[0] = parts["plain"]
    for key, group in parts["measured"].items():
        normal = parts["facing"][key]
        axis = int(np.argmax(np.abs(normal)))
        for view in (("left",), ("front", "back"), ("top",))[axis]:
            if axis == 1 and view == "back" and len(parts["measured"]) > 6:
                continue
            card = nearest(group, centre, normal)
            twin = parts["twins"][key][group.index(card)]
            render(f"measured-{key}-{view}", parts, view, [card])
            render(f"fused-{key}-{view}", parts, view, [twin])
    if parts["between"]:
        first = next(iter(parts["facing"].values()))
        view = ("left", "front", "top")[int(np.argmax(np.abs(first)))]
        render(f"fused-between-planes-{view}", parts, view, [parts["between"]])
    everything = [group[len(group) // 2] for group in parts["measured"].values()]
    if everything:
        render("measured-geometry", parts, "oblique", everything)
    for view in ("front", "back", "left"):
        render(f"volume-{view}", parts, view, [parts["fog"]], size=(800, 800), samples=16)
    if parts["surface"]:
        for view in ("front", "back", "left", "oblique"):
            render(f"surface-{view}", parts, view, [parts["surface"]], samples=32)
    if parts["context"]:
        extra = [by_label[k] for k in ("sagittal",) if k in by_label]
        render("context-left", parts, "left", parts["context"] + extra, samples=32)
        render("context-oblique", parts, "oblique", parts["context"] + cuts, samples=32)
        render("context-back", parts, "oblique back", parts["context"] + cuts, samples=32)


def tidy(parts):
    """What is visible when the file is opened: the three cuts and the context model."""
    scene = bpy.context.scene
    shown = set(parts["cuts"]) | set(parts["context"])
    for obj in scene.objects:
        if obj.type in ("MESH", "VOLUME"):
            obj.hide_render = False
            obj.hide_viewport = obj not in shown
    scene.camera = parts["cameras"]["oblique"]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("build")
    p.add_argument("out")
    p.add_argument("--context")
    p.add_argument("--shots", action="store_true")
    p.add_argument("--only", help="render only the shots whose name starts with this")
    args = p.parse_args(sys.argv[sys.argv.index("--") + 1 :])
    parts = build(args)
    path = Path(args.out).resolve() / "claude-ortho.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(path))
    parts["fog"].data.filepath = "//claude-ortho.vdb"
    if args.shots:
        shots(parts)
    tidy(parts)
    bpy.ops.wm.save_as_mainfile(filepath=str(path))
    print("saved", path)


if __name__ == "__main__":
    main()
