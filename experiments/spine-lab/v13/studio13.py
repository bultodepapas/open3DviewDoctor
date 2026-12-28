"""Offline layered scene with native, voxel-centred slice atlases and individually inspectable planes."""

import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

import bpy
import numpy as np

LAB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LAB / "v12"))
from studio12 import (
    add_card,
    anatomy,
    arrays,
    checked,
    compose,
    corners,
    drive,
    geometry,
    image,
    inspect_cards,
    layout,
    seal,
    set_control,
    sha,
    store,
    volume_object,
    world,
)

START = """V13   /   Disc boundary review

Private research scene. These are partial estimates. No clinical interpretation.
The original images are packed. See the MRI index below for card numbers.
Use the Outliner to isolate parts. Do not enable Python scripts.

Scene Properties > Custom Properties
Disc_view  0 = Original disc meshes from V12 without the green patches.
           1 = Conservative review. Only supported changes are enabled.
           2 = Illustrated disc and attachment zone (opens here). Inferred.
               The disc and its potential attachment share one continuous
               mesh. This cannot separate cartilage, annulus or ligaments.
Muscle_detail   0 = broad muscle groups. 1 = local muscle fragments.
                Flat ends represent limited coverage. Both views are partial.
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


def variants(scene, guide):
    original, extended, detail = [arrays(k + ".npz") for k in ["reference", "envelope", "detail"]]
    scene["Disc_view"] = 2
    scene.id_properties_ui("Disc_view").update(
        min=0, max=2, description="0 reference | 1 reviewed | 2 inferred attachment envelope"
    )
    scene["Muscle_detail"] = 0
    scene.id_properties_ui("Muscle_detail").update(
        min=0, max=1, description="0 group estimates | 1 muscle fragments"
    )
    extra = bpy.data.collections.new("Muscles · Local detail")
    scene.collection.children.link(extra)
    for key, pair in detail.items():
        anatomy(extra, key, guide["detail"][key], pair)
    for obj in scene.objects:
        key = obj.get("Part")
        if key in original:
            obj.shape_key_add(name="Basis", from_mix=False)
            for mode, label, arr in [
                (0, "V12 disc", original),
                (2, "Inferred attachment", extended),
            ]:
                kb = obj.shape_key_add(name=label, from_mix=False)
                kb.data.foreach_set(
                    "co", np.ascontiguousarray(arr[key][0] / 1000, dtype="f").ravel()
                )
                drive(scene, kb, "value", "Disc_view", f"setting == {mode}")
            obj["Guide"] = "Disc_view in Scene Properties. Basis is the conservative review."
        if key in detail or key in guide["broad"]:
            for name in ("hide_viewport", "hide_render"):
                drive(
                    scene,
                    obj,
                    name,
                    "Muscle_detail",
                    "setting == 0" if key in detail else "setting == 1",
                )
    return original, extended, detail


def verify(sc, guide, parts, alternatives):
    from mathutils.bvhtree import BVHTree

    original, extended, detail = alternatives
    inventory = {o["Part"]: o for o in sc.objects if "Part" in o}
    if (
        set(inventory) != parts.keys() | detail.keys()
        or sc["Disc_view"] != 2
        or sc["Muscle_detail"] != 0
    ):
        raise ValueError("Scene inventory")
    stats = {}
    seen = {}
    checked_pairs = set()
    errors = {}
    for mode in (0, 1, 2):
        set_control(sc, "Disc_view", mode)
        for style in (0, 1):
            deps = set_control(sc, "Muscle_detail", style)
            want = dict(parts)
            if mode != 1:
                want.update(original if mode == 0 else extended)
            if style:
                for key in guide["broad"]:
                    del want[key]
                want.update(detail)
            active = {}
            for k, ob in inventory.items():
                if ob.visible_get() != (k in want) or ob.hide_render == (k in want):
                    raise ValueError(f"Visibility {k} {mode} {style}")
                if k not in want:
                    continue
                v, f = want[k]
                p = world(ob, deps)
                faces = np.empty(f.shape, "i")
                ob.evaluated_get(deps).data.loops.foreach_get("vertex_index", faces.ravel())
                err = float(np.linalg.norm(p - v, axis=1).max())
                if not np.isfinite(err) or err > 0.0002 or not np.array_equal(f, faces):
                    raise ValueError(f"Geometry mismatch {k} {mode} {err}")
                errors[k] = max(err, errors.get(k, 0))
                ident = (k, mode if k in original else -1)
                if ident not in seen:
                    tree = BVHTree.FromPolygons(p.tolist(), faces.tolist(), all_triangles=True)
                    if any(
                        i < j and not set(faces[i]).intersection(faces[j])
                        for i, j in tree.overlap(tree)
                    ):
                        raise ValueError("Self crossing " + k)
                    seen[ident] = (tree, p.copy())
                tree, previous = seen[ident]
                if not np.array_equal(p, previous):
                    raise ValueError("Inconsistent driver")
                for other, previous in active.items():
                    pair = frozenset((ident, other))
                    if pair not in checked_pairs:
                        if previous.overlap(tree):
                            raise ValueError(f"Crossing {ident} {other}")
                        checked_pairs.add(pair)
                active[ident] = tree
            stats[f"{mode}-{style}"] = len(active)
            print("Reopened and checked", mode, style, len(active), flush=True)
    return errors, {
        "passed": True,
        "states": stats,
        "unique_pairs": len(checked_pairs),
        "unique_surfaces": len(seen),
    }


def build(
    guide,
    parts,
    volumes,
    cards,
    hashes,
    *,
    title="V13 · Disc and attachment review",
    instructions=START,
    add_variants=variants,
    check_variants=verify,
):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.name = title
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
    alternatives = add_variants(scene, guide)
    scene["MR_card"] = 0
    scene.id_properties_ui("MR_card").update(
        min=0, max=len(guide["cards"]), description="Original plane number · 0 hides all"
    )
    layer = bpy.data.collections.new("MRI · Registered slices")
    scene.collection.children.link(layer)
    notes = instructions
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
        set_control(sc, "MR_volume", 0)
        errors, contacts = check_variants(sc, guide, parts, alternatives)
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
    if mode != "render":
        # The muscle selector drives render visibility. Detach it only in the
        # unsaved render session, before isolating the spine or signal volume.
        for obj in sc.objects:
            if obj.get("kind") == "muscle":
                obj.driver_remove("hide_render")
                obj.hide_render = True
    if mode in ("close", "old", "fit", "side"):
        version = {"old": 0, "fit": 1, "close": 2, "side": 2}[mode]
        if "Model_view" in sc:
            # Preserve exclusive visibility when isolating a model for a still.
            set_control(sc, "Model_view", 0 if mode == "side" else version)
            for obj in sc.objects:
                if "Part" in obj:
                    hidden = obj.hide_render
                    obj.driver_remove("hide_render")
                    obj.hide_render = hidden
        else:
            set_control(sc, "Disc_view", version)
        keep = [
            o for o in sc.objects if "Part" in o and not o.hide_render and o.get("layer") == "Spine"
        ]
        refs = [o for o in keep if o.get("kind") == "disc"]
        refs.sort(key=lambda ob: sum(v.co.z for v in ob.data.vertices) / len(ob.data.vertices))
        target = refs[0]
        key = target["Part"]
        names = [key] + json.loads(Path("guide.json").read_text())["parts"][key]["related"]
        for ob in sc.objects:
            if "Part" in ob and (ob not in keep or (mode != "side" and ob["Part"] not in names)):
                ob.hide_render = True
        # Camera-space close-up with identical lens and orientation across all three modes.
        from mathutils import Vector

        if mode != "side":
            reference = sc.objects[key] if "Model_view" in sc else target
            points = np.array([v.co[:] for v in reference.data.vertices])
            center = Vector(points.mean(0)) + Vector((0, 0.003, 0))
            sc.camera.data.ortho_scale = 0.080
            sc.render.resolution_x = 1100
            sc.render.resolution_y = 760
        else:
            points = np.array([v.co[:] for ob in keep for v in ob.data.vertices])
            center = Vector((points.min(0) + points.max(0)) / 2)
            sc.camera.data.ortho_scale = float(np.ptp(points[:, 2])) * 1.08
            sc.render.resolution_x = 620
            sc.render.resolution_y = 1200
        direction = Vector((1.0, -0.19, 0.05)).normalized()
        sc.camera.location = center + direction * 0.8
        sc.camera.rotation_euler = (-direction).to_track_quat("-Z", "Y").to_euler()
        sc.cycles.samples = 9
        filename = mode + ".png"
    if mode == "volume":
        for ob in sc.objects:
            if "Part" in ob:
                ob.driver_remove("hide_render")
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
    if mode in ("render", "volume", "close", "old", "fit", "side"):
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
        *guide["inputs"],
        "review.json",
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
    if hashes["review.json"] != guide["review"] or any(
        hashes[name] != h for name, h in guide["inputs"].items()
    ):
        raise ValueError("Inconsistent review")
    build(guide, parts, volumes, cards, hashes)


if __name__ == "__main__":
    main(sys.argv[1])
