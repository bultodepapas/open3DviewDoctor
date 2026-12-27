# SPDX-License-Identifier: GPL-3.0-or-later
"""The operations that need Blender, and the way in and out of it.

Meshes go into Blender with patient LPS millimetres as Blender units, unturned and unscaled, and
come back the same way. Blender stores 32-bit floats: a round trip moves a point by at most about
0.00002 mm at 200 mm from the origin.
"""

from __future__ import annotations

import bpy
import numpy as np

from . import meshes


def to_object(points, triangles, name="part"):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(points.tolist(), [], triangles.tolist())
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def from_object(obj):
    """Points and triangles of an object as Blender would draw it, modifiers applied."""
    graph = bpy.context.evaluated_depsgraph_get()
    source = obj.evaluated_get(graph)
    mesh = source.to_mesh()
    mesh.calc_loop_triangles()
    points = np.empty(3 * len(mesh.vertices), dtype=np.float32)
    mesh.vertices.foreach_get("co", points)
    corners = np.empty(3 * len(mesh.loop_triangles), dtype=np.int32)
    mesh.loop_triangles.foreach_get("vertices", corners)
    matrix = np.array(source.matrix_world, dtype=np.float64)
    source.to_mesh_clear()
    points = points.reshape(-1, 3).astype(np.float64) @ matrix[:3, :3].T + matrix[:3, 3]
    triangles = corners.reshape(-1, 3).astype(np.int64)
    if np.linalg.det(matrix[:3, :3]) < 0:
        raise ValueError("the object is mirrored")
    return points, triangles


def _with_modifier(piece, kind, **settings):
    obj = to_object(piece.points, piece.triangles)
    try:
        modifier = obj.modifiers.new("m", kind)
        for name, value in settings.items():
            setattr(modifier, name, value)
        points, triangles = from_object(obj)
    finally:
        data = obj.data
        bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.meshes.remove(data)
    if not len(triangles):
        raise ValueError("nothing is left of the surface")
    points, triangles = meshes.compact(points, triangles)
    return points, meshes.outward(points, triangles)


def decimate(piece, keep):
    return _with_modifier(piece, "DECIMATE", decimate_type="COLLAPSE", ratio=keep)


def remesh(piece, size_mm):
    return _with_modifier(
        piece, "REMESH", mode="VOXEL", voxel_size=size_mm, adaptivity=0.0, use_smooth_shade=False
    )


BLENDER_OPERATIONS = {"decimate": decimate, "remesh": remesh}
