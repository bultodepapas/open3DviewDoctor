"""Blender manifold unions using staged arrays only. Recheck all outputs outside Blender."""

import json
import sys
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "v12"))
from studio12 import arrays, checked, seal, store


def make(pair, name):
    v, f = pair
    me = bpy.data.meshes.new(name)
    me.from_pydata(v.tolist(), [], f.tolist())
    if me.validate():
        raise ValueError("Invalid input")
    obj = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(obj)
    return obj


def join(source, patch):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    base = make(source, "source")
    tool = make(patch, "proposal")
    boolean = base.modifiers.new("Local union", "BOOLEAN")
    boolean.operation = "UNION"
    boolean.object = tool
    boolean.solver = "MANIFOLD"
    base.modifiers.new("Triangles", "TRIANGULATE")
    deps = bpy.context.evaluated_depsgraph_get()
    result = base.evaluated_get(deps).data
    v = np.empty(3 * len(result.vertices), "f")
    f = np.empty(len(result.loops), "i")
    result.vertices.foreach_get("co", v)
    result.loops.foreach_get("vertex_index", f)
    if len(f) != 3 * len(result.polygons):
        raise ValueError("Expected triangles")
    return v.reshape(-1, 3).astype(float), f.reshape(-1, 3)


if __name__ == "__main__":
    checked("inputs.json")
    identity = checked("proposal.npz")
    if json.loads(Path("inputs.json").read_bytes())["staged"] != identity:
        raise ValueError("Proposal changed")
    items = arrays("proposal.npz")
    src = items.pop("base")
    result = {}
    for key, pair in items.items():
        v, f = join(src, pair)
        print(key, len(v), len(f), flush=True)
        result[key + "__v"] = v
        result[key + "__f"] = f
    with open("merged.npz", "xb") as file:
        np.savez_compressed(file, **result)
    seal("merged.npz")
    store(
        "union.json",
        {"proposal": identity, "result": checked("merged.npz"), "blender": bpy.app.version_string},
    )
