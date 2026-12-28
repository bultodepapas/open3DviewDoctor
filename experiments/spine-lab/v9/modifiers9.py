"""Raw native Blender proposals. Run via modifiers.sh. Preserve mesh indexing in millimetres."""

import hashlib
import io
import json
from pathlib import Path

import bpy
import numpy as np

SRC = Path(__file__).parents[3] / "data/spine-lab/round7/v7.npz"
DEST = Path("modifiers.npz")
SETTINGS = {
    "smooth": [{"type": "SMOOTH", "factor": 0.38, "iterations": 2}],
    "paired": [
        {"type": "SMOOTH", "factor": factor, "iterations": 1}
        for factor in (0.52, -0.53, 0.52, -0.53)
    ],
    "laplace": [
        {
            "type": "LAPLACIANSMOOTH",
            "lambda_factor": 0.15,
            "lambda_border": 0.0,
            "iterations": 2,
            "use_volume_preserve": True,
            "use_normalized": True,
        }
    ],
}


def seal(path):
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    with Path(str(path) + ".sha256").open("x") as f:
        f.write(digest + "\n")
    return digest


def read_points(data, faces, count):
    if (
        len(data.vertices) != count
        or len(data.polygons) != len(faces)
        or len(data.loops) != faces.size
    ):
        raise ValueError("Topology changed")
    indices = np.empty(faces.size, np.int32)
    data.loops.foreach_get("vertex_index", indices)
    if not np.array_equal(indices.reshape(faces.shape), faces):
        raise ValueError("Triangle indices or winding changed")
    pts = np.empty((count, 3), np.float32)
    data.vertices.foreach_get("co", pts.ravel())
    if not np.isfinite(pts).all():
        raise ValueError("Non-finite positions")
    return pts


def trials(name, pts, faces):
    if pts.ndim != 2 or pts.shape[1] != 3 or not len(pts) or not np.isfinite(pts).all():
        raise ValueError("Invalid vertices")
    if (
        faces.ndim != 2
        or faces.shape[1] != 3
        or not len(faces)
        or faces.dtype.kind not in "iu"
        or faces.min() < 0
        or faces.max() >= len(pts)
    ):
        raise ValueError("Invalid triangles")
    data = bpy.data.meshes.new(name)
    obj = bpy.data.objects.new(name, data)
    try:
        data.from_pydata(pts.tolist(), [], faces.tolist())
        data.update()
        bpy.context.scene.collection.objects.link(obj)
        if not np.array_equal(read_points(data, faces, len(pts)), pts.astype(np.float32)):
            raise ValueError("Initial indexing mismatch")
        for label, stack in SETTINGS.items():
            obj.modifiers.clear()
            for spec in stack:
                m = obj.modifiers.new(label, spec["type"])
                for field, value in spec.items():
                    if field != "type":
                        setattr(m, field, value)
                        if not np.isclose(getattr(m, field), value):
                            raise ValueError("Blender clamped " + field)
            bpy.context.view_layer.update()
            ev = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
            prop = read_points(ev.data, faces, len(pts))
            distances = np.linalg.norm(prop.astype(float) - pts, axis=1)
            if not distances.max() > 0:
                raise ValueError(f"Modifier {label} did not deform {name}")
            yield (
                label,
                prop,
                {
                    "mean_mm": float(distances.mean()),
                    "median_mm": float(np.median(distances)),
                    "p95_mm": float(np.percentile(distances, 95)),
                    "max_mm": float(distances.max()),
                },
            )
    finally:
        bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.meshes.remove(data)


def run():
    raw = SRC.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != Path(str(SRC) + ".sha256").read_text().strip():
        raise ValueError("Source integrity failure")
    result = {}
    movement = {}
    with np.load(io.BytesIO(raw), allow_pickle=False) as z:
        for member in z.files:
            if not member.endswith("__v") or not member.startswith(
                ("vertebrae_", "intervertebral_disc_")
            ):
                continue
            name = member[:-3]
            movement[name] = {}
            for label, prop, stats in trials(name, z[member], z[name + "__f"]):
                result[name + "__" + label] = prop
                movement[name][label] = stats
            print(name, {k: round(s["max_mm"], 5) for k, s in movement[name].items()}, flush=True)
    if not result:
        raise ValueError("No supported input parts")
    with DEST.open("xb") as file:
        np.savez_compressed(file, **result)
    with np.load(DEST, allow_pickle=False) as check:
        if set(check.files) != result.keys() or any(
            not np.array_equal(check[k], v) for k, v in result.items()
        ):
            raise ValueError("Output replay mismatch")
    report = {
        "blender": bpy.app.version_string,
        "version": 9,
        "input_sha256": digest,
        "output_sha256": seal(DEST),
        "settings": SETTINGS,
        "absolute_positions_mm": True,
        "triangle_indices_unchanged": True,
        "raw_movement": movement,
        "status": "Raw proposed coordinates only. Require independent displacement limits and geometric checks.",
    }
    path = Path("modifiers.json")
    with path.open("x") as file:
        json.dump(report, file, indent=2, allow_nan=False)
    seal(path)
    print("Verified", len(result), "proposals", bpy.app.version_string, flush=True)


if __name__ == "__main__":
    run()
