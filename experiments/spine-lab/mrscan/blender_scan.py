"""Run via blender.sh with local Blender Python. Never execute embedded scripts."""

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "gold"))
import studio_gold as studio


def read(name):
    studio.checked(name)
    return json.loads(Path(name).read_bytes())


def edition():
    name = read("scan.json").get("edition", "GOLD 02")
    if name not in ("GOLD 02", "GOLD 03"):
        raise ValueError("Unexpected scene edition")
    return name


def read_scene():
    plan = read("scan.json")
    for name in ("gold.blend", "guide.json"):
        if studio.checked(name) != plan["files"][name]:
            raise ValueError("Unbound scene")
    scene = studio.open_default(Path("gold.blend"))
    if not scene.name.startswith(edition() + " ·"):
        raise ValueError("Scene edition mismatch")
    return scene


def coordinates(scene):
    deps = studio.set_control(scene, "Show_context", 1)
    version = edition()
    arrays = {}
    for ob in scene.objects:
        if ob.get("Version") != version or "Part" not in ob:
            continue
        key = ob["Part"]
        if not ob.visible_get() or key + "__v" in arrays:
            raise ValueError("Invalid surface selection")
        mesh = ob.evaluated_get(deps).data
        sizes = np.empty(len(mesh.polygons), "i")
        mesh.polygons.foreach_get("loop_total", sizes)
        if not np.all(sizes == 3):
            raise ValueError("Expected triangles")
        faces = np.empty((len(sizes), 3), "i")
        mesh.loops.foreach_get("vertex_index", faces.ravel())
        arrays[key + "__v"] = studio.world(ob, deps)
        arrays[key + "__f"] = faces
    if set(arrays) != {k + tag for k in read("guide.json")["parts"] for tag in ("__v", "__f")}:
        raise ValueError("Missing geometry")
    studio.set_control(scene, "Show_context", 0)
    return arrays


def extract():
    scene = read_scene()
    arrays = coordinates(scene)
    with Path("world.npz").open("xb") as f:
        np.savez_compressed(f, **arrays)
    studio.seal("world.npz")
    studio.store(
        "extracted.json",
        {
            "scene": studio.checked("gold.blend"),
            "world": studio.checked("world.npz"),
            "parts": len(arrays) // 2,
        },
    )


def color_driver(scene, target, prop, i, original, gray):
    driver = target.driver_add(prop, i).driver
    var = driver.variables.new()
    var.name = "display"
    ref = var.targets[0]
    ref.id_type = "SCENE"
    ref.id = scene
    ref.data_path = '["Disc_signal"]'
    driver.expression = f"{gray:.8f} if display else {original:.8f}"
    if not driver.is_simple_expression:
        raise ValueError("Unexpected material driver")


def signal(scene, results):
    studio.control(
        scene,
        "Disc_signal",
        1,
        "1 = relative central signal by disc in sagittal T2. Illustrative only.",
    )
    version = edition()
    values = dict(zip(results["columns"], results["series"]["source"]["weights"][2], strict=True))
    for ob in scene.objects:
        if ob.get("Version") != version or ob.get("kind") != "disc":
            continue
        value = abs(values[ob["Part"].removeprefix("intervertebral_disc_")])
        ob["Central_signal_T2"] = value
        ob.id_properties_ui("Central_signal_T2").update(
            description="Relative fitted display amplitude. No water or tissue measurement."
        )
        mat = ob.data.materials[0]
        if version == "GOLD 03" and mat.users == 2:
            # The illustrative half-disc shares the original display material.
            ob.data.materials[0] = mat.copy()
            mat = ob.data.materials[0]
        if mat.users != 1:
            raise ValueError("Expected a dedicated material")
        gray = ((value + 0.055) / 1.055) ** 2.4 if value > 0.04045 else value / 12.92
        socket = mat.node_tree.nodes["Principled BSDF"].inputs["Base Color"]
        for i in range(3):
            color_driver(scene, mat, "diffuse_color", i, mat.diffuse_color[i], gray)
            color_driver(scene, socket, "default_value", i, socket.default_value[i], gray)


def verify(scene, rows, digests):
    import hashlib

    from validate_scene import check_grid

    if scene["Sim_view"] or scene["Disc_signal"]:
        raise ValueError("Nonzero starting switches")
    actual = coordinates(scene)
    with np.load("world.npz", allow_pickle=False) as z:
        if actual.keys() != set(z.files) or any(
            not np.array_equal(a, z[k]) for k, a in actual.items()
        ):
            raise ValueError("Scanner changed a surface")
    original = [ob for ob in scene.objects if "MR_index" in ob]
    synthetic = [ob for ob in scene.objects if "Sim_index" in ob]
    if len(synthetic) != len(rows) or len(original) != len(rows):
        raise ValueError("Card count")
    errors = []
    for mode in (0, 1):
        studio.set_control(scene, "Sim_view", mode)
        for i, row in enumerate(rows, 1):
            deps = studio.set_control(scene, "MR_card", i)
            visible = [ob for ob in original + synthetic if ob.visible_get()]
            field = "Sim_index" if mode else "MR_index"
            if len(visible) != 1 or visible[0].get(field) != i:
                raise ValueError("Wrong scan visibility")
            ob = visible[0]
            errors.append(check_grid(ob, row, deps)[0])
            if mode:
                packed = ob.data.materials[0].node_tree.nodes.active.image.packed_file
                if hashlib.sha256(packed.data).hexdigest() != digests[i - 1]:
                    raise ValueError("Packed simulation changed")
    if not max(errors) < studio.TOLERANCE_MM:
        raise ValueError("Misaligned plane")
    discs = [ob for ob in scene.objects if "Central_signal_T2" in ob]
    if not discs:
        raise ValueError("No discs")
    for switch in (1, 0):
        deps = studio.set_control(scene, "Disc_signal", switch)
        for ob in discs:
            mat = ob.data.materials[0].evaluated_get(deps)
            rgb = np.array(mat.diffuse_color[:3])
            if switch:
                s = ob["Central_signal_T2"]
                ref = ((s + 0.055) / 1.055) ** 2.4 if s > 0.04045 else s / 12.92
                if not np.allclose(rgb, ref, atol=1e-6):
                    raise ValueError("Signal display mismatch")
            elif np.ptp(rgb) < 0.01:
                raise ValueError("Did not restore material")
    return {
        "cards": len(rows),
        "paired": len(errors) // 2,
        "discs": len(discs),
        "max_plane_mm": max(errors),
        "unchanged_world": True,
        "version": studio.bpy.app.version_string,
    }


def pack():
    import os
    import tempfile

    scene = read_scene()
    rows = read("guide.json")["cards"]
    results = read("results.json")
    if (
        studio.checked("geometry.json") != results["geometry"]
        or read("geometry.json")["plan"] != studio.checked("scan.json")
        or read("extracted.json")["world"] != studio.checked("world.npz")
    ):
        raise ValueError("Stale images")
    layer = studio.group(scene.collection, "06 · Synthetic MRI · model support only")
    studio.control(scene, "Sim_view", 1, "MR_card shows acquired (0) or synthetic (1) planes")
    signal(scene, results)
    for ob in scene.objects:
        if "MR_index" in ob:
            studio.neural.add_gate(scene, ob, "Sim_view", "sim", " or sim == 1")
    digests = []
    for i, row in enumerate(rows, 1):
        key = row["series"]
        n = row["slice"]
        name = f"{key}-{n}-local.png"
        path = "images/" + name
        digest = results["series"][key]["frames"][str(n)]["files"][name]
        if digest != studio.checked(path):
            raise ValueError("Synthetic image changed")
        digests.append(digest)
        label = "Simulation · " + row["label"]
        studio.add_card(scene, layer, i, dict(row, file=path, label=label))
        ob = layer.objects[f"{i:03} · {label}"]
        ob["Sim_index"] = i
        del ob["MR_index"]
        studio.neural.add_gate(scene, ob, "Sim_view", "sim", " or sim == 0")
    scene.name = edition() + " · Synthetic MRI"
    notes = studio.bpy.data.texts["START HERE"]
    notes.from_string(
        """VIRTUAL MRI   /   Private experiment. Keep scripts disabled.
Scene Properties > Custom Properties. In Solid shading use Texture for planes.
Select MR_card from the register below. Sim_view 0 shows the acquired card
with its earlier window. Sim_view 1 shows the level-adjusted synthetic card.
Use GOLD 02, leave MR_volume and Neural_view at 0. Hide anatomy for a clear view.
In simulated planes black outside the model means no reconstructed signal.
Use the offline HTML for the matched window, coverage mask and signed residuals.

Disc_signal 1 uses a uniform grey per GOLD 02 disc in Solid > Material or
Material Preview. This encodes the fitted central T2 display amplitude only.
The internal model has a graded core and rim. No water content, quantitative T2,
tissue identity or clinical finding is implied. The maps are static snapshots.
Restore Disc_signal 0 for the previous materials.

""".replace("GOLD 02", edition())
        + notes.as_string()
    )
    if "control" in results:
        scene.name = edition() + " · Fixed central signal"
        notes.from_string(
            """CONTROL   /   Parent central contributions and signal amplitudes
Sim_view 1 preserves GOLD 02 central contributions where they still fit.
Additional disc weight is assigned to the rim. Disc_view is a separate
geometry illustration and keeps the default gradient. Use MR_card with
Disc_view 0 for the control. Disc_signal uses the parent amplitude.

"""
            + notes.as_string()
        )
    studio.set_control(scene, "MR_card", 0)
    with tempfile.TemporaryDirectory(dir=os.environ["TMPDIR"]) as tmp:
        path = Path(tmp) / "scanner.blend"
        studio.bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True, relative_remap=False)
        report = verify(studio.open_default(path), rows, digests)
        report.update(hash=studio.sha(path), results=studio.checked("results.json"))
        os.link(path, path.name)
        studio.seal(path.name)
        studio.store("reopened.json", report)


if __name__ == "__main__":
    {"extract": extract, "pack": pack}[sys.argv[1]]()
