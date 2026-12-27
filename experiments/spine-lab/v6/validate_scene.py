"""Run inside the offline Blender sandbox. Check LPS space, card pixel centres, triangles and controls."""

import hashlib
import json
from pathlib import Path

import bpy
import numpy as np
from mathutils.bvhtree import BVHTree


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def checked(file):
    if sha(file) != Path(str(file) + ".sha256").read_text().strip():
        raise ValueError("Digest mismatch")
    return Path(file).resolve()


def write(file, data):
    Path(file).write_text(json.dumps(data, indent=2, allow_nan=False))
    Path(str(file) + ".sha256").write_text(sha(file) + "\n")


def arrays(file):
    with np.load(checked(file), allow_pickle=False) as z:
        return {k[:-3]: (z[k], z[k[:-3] + "__f"]) for k in z if k.endswith("__v")}


def geometry(parts):
    trees = {}
    crossings = {}
    internal = {}
    for key, (v, f) in parts.items():
        tree = BVHTree.FromPolygons(v.tolist(), f.tolist(), all_triangles=True)
        internal[key] = sum(
            1 for i, j in tree.overlap(tree) if i < j and not set(f[i]).intersection(f[j])
        )
        for other, existing in trees.items():
            hits = existing.overlap(tree)
            if hits:
                crossings[other + " / " + key] = len(hits)
        trees[key] = tree
    return {
        "between": crossings,
        "self": internal,
        "passed": not crossings and not any(internal.values()),
    }


def world(obj, deps):
    ev = obj.evaluated_get(deps)
    verts = np.empty((len(ev.data.vertices), 3), "f")
    ev.data.vertices.foreach_get("co", verts.ravel())
    m = np.array(ev.matrix_world)
    return 1000 * (verts @ m[:3, :3].T + m[:3, 3])


def check_grid(ob, row, dg):
    p = world(ob, dg)
    a = np.array(row["matrix"])
    w, h = row["size"]
    u = (p[1] - p[0]) / w
    v = (p[3] - p[0]) / h
    samples = np.array([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1], [(w - 1) / 2, (h - 1) / 2]])
    physical = samples @ a[:3, :2].T + a[:3, 3]
    computed = p[0] + (samples + 0.5) @ np.stack([u, v])
    wrong = p[0] + samples @ np.stack([u, v])
    if len(p) != 4 or np.linalg.norm(p[2] - (p[1] + p[3] - p[0])) > 0.0002:
        raise ValueError("Warped plane")
    tex = ob.data.materials[0].node_tree.nodes.active.image
    if list(tex.size) != row["size"] or not tex.packed_file:
        raise ValueError("Texture mismatch")
    uv = ob.data.uv_layers.active.data
    for loop in ob.data.loops:
        if not np.allclose(uv[loop.index].uv, [(0, 1), (1, 1), (1, 0), (0, 0)][loop.vertex_index]):
            raise ValueError("Pixel flip")
    return [float(np.max(np.linalg.norm(x - physical, axis=1))) for x in (computed, wrong)]


def verify(sc, parts, rows):
    if sc.unit_settings.system != "METRIC" or sc.unit_settings.scale_length != 1.0:
        raise ValueError("Invalid units")
    hidden = [c for c in bpy.data.collections if c.hide_viewport]
    for col in hidden:
        col.hide_viewport = False
    bpy.context.view_layer.update()
    deps = bpy.context.evaluated_depsgraph_get()
    errors = {}
    for k, (v, f) in parts.items():
        obj = sc.objects[k]
        ev = obj.evaluated_get(deps)
        coords = world(obj, deps)
        faces = np.empty(f.shape, "i")
        ev.data.loops.foreach_get("vertex_index", faces.ravel())
        if coords.shape != v.shape or not np.array_equal(f, faces):
            raise ValueError("Unexpected topology")
        errors[k] = float(np.max(np.linalg.norm(coords - v, axis=1)))
    cards = sorted(
        (o for o in sc.objects if "Plano" in o or "MR_index" in o),
        key=lambda o: o.get("MR_index", o.get("Plano")),
    )
    err = np.array([check_grid(o, row, deps) for o, row in zip(cards, rows, strict=True)])
    for col in hidden:
        col.hide_viewport = True
    bpy.context.view_layer.update()
    if max(errors.values()) > 0.0002 or err[:, 0].max() > 0.0002:
        raise ValueError("Mesh or grid inconsistency")
    return {
        "blender": bpy.app.version_string,
        "parts": len(parts),
        "max_vertex_mm": max(errors.values()),
        "planes": len(rows),
        "max_card_mm": float(err[:, 0].max()),
        "corner_as_center_mm": [float(err[:, 1].min()), float(err[:, 1].max())],
    }


def main():
    bpy.ops.wm.open_mainfile(filepath=str(checked("input.blend")), use_scripts=False)
    parts = arrays("layered.npz")
    rows = json.loads(checked("planes.json").read_text())
    info = verify(bpy.context.scene, parts, rows)
    print(info, flush=True)
    print("scene", list(bpy.context.scene.keys()))
    print("objects", [(k, list(bpy.context.scene.objects[k].keys())) for k in list(parts)[::8]])
    print("collections", [c.name for c in bpy.data.collections])
    print("mats", [m.name for m in bpy.data.materials if not m.name.startswith("RM")])
    print("color modes", bpy.types.View3DShading.bl_rna.properties["color_type"].enum_items.keys())
    frozen = json.loads(checked("frozen.json").read_text())["inputs"]
    report = {}
    for tag, digest in frozen.items():
        path = tag + ".npz"
        if sha(path) != digest:
            raise ValueError("Unexpected geometry")
        report[tag] = geometry({**parts, **arrays(path)})
        print(tag, report[tag]["passed"], report[tag]["between"], flush=True)
    write("preflight.json", {"grid": info, "inputs": frozen, "contacts": report})


if __name__ == "__main__":
    main()
