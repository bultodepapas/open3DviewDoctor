"""Round-trip the actual Blender mesh, retaining the correspondence to the scored arrays."""

import hashlib
import sys
from pathlib import Path

import bpy
import numpy as np


def checked(path):
    if (
        hashlib.sha256(path.read_bytes()).hexdigest()
        != Path(str(path) + ".sha256").read_text().strip()
    ):
        raise ValueError("Digest differs")
    return str(path.resolve())


def extract(src, ref, dst):
    bpy.ops.wm.open_mainfile(filepath=checked(src), load_ui=False, use_scripts=False)
    items = {}
    with np.load(checked(ref), allow_pickle=False) as archive:
        for k in [key[:-3] for key in archive if key.endswith("__v")]:
            ob = bpy.context.scene.objects[k]
            if (
                not np.allclose(np.array(ob.matrix_world), np.eye(4))
                or ob.modifiers
                or ob.data.shape_keys
            ):
                raise ValueError("Requires fixed LPS objects")
            vertices = np.empty((len(ob.data.vertices), 3), "f")
            ob.data.vertices.foreach_get("co", vertices.ravel())
            faces = np.empty((len(ob.data.polygons), 3), "i")
            ob.data.loops.foreach_get("vertex_index", faces.ravel())
            vertices *= 1000
            if (
                not np.array_equal(faces, archive[k + "__f"])
                or np.max(abs(vertices - archive[k + "__v"])) > 0.0001
            ):
                raise ValueError("Mismatch")
            items[k + "__v"] = vertices
            items[k + "__f"] = faces
            items[k + "__s"] = archive[k + "__s"]
    np.savez_compressed(dst, **items)
    Path(str(dst) + ".sha256").write_text(hashlib.sha256(dst.read_bytes()).hexdigest() + "\n")
    print("Blender LPS extraction", len(items) // 3)


if __name__ == "__main__":
    extract(*map(Path, sys.argv[1:]))
