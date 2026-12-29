"""Read back untransformed GOLD surfaces after reopening with scripts disabled."""

import numpy as np


def check_visibility(obj, expected):
    """Check the active view layer and both object switches after updating the scene."""
    if (
        obj.visible_get() != expected
        or obj.hide_viewport == expected
        or obj.hide_render == expected
        or (expected and not obj.visible_camera)
    ):
        raise ValueError("Unexpected viewport or render visibility")


def check_drivers(obj, scene):
    """Require matching simple visibility drivers bound to this scene's controls.

    Check each expected control state separately. Matching drivers alone cannot
    verify that the expression selects the correct surfaces.
    """
    animation = obj.animation_data
    if not animation or animation.action or animation.nla_tracks or len(animation.drivers) != 2:
        raise ValueError("Expected only two visibility drivers")
    drivers = {}
    for curve in animation.drivers:
        driver = curve.driver
        if (
            curve.mute
            or not curve.is_valid
            or driver.type != "SCRIPTED"
            or not driver.is_simple_expression
            or not driver.is_valid
            or not driver.variables
        ):
            raise ValueError("Invalid visibility driver")
        bindings = {}
        for var in driver.variables:
            if var.type != "SINGLE_PROP" or len(var.targets) != 1:
                raise ValueError("Expected a single scene property")
            target = var.targets[0]
            path = target.data_path
            if (
                target.id_type != "SCENE"
                or target.id != scene
                or not path.startswith('["')
                or not path.endswith('"]')
                or path[2:-2] not in scene
                or var.name in bindings
            ):
                raise ValueError("Wrong scene control")
            bindings[var.name] = path
        drivers[curve.data_path] = driver.expression, bindings
    if set(drivers) != {"hide_viewport", "hide_render"} or (
        drivers["hide_viewport"] != drivers["hide_render"]
    ):
        raise ValueError("Mismatched visibility drivers")


def _groups(obj, expected):
    names = {group.index: group.name for group in obj.vertex_groups}
    if set(names.values()) != set(expected):
        raise ValueError("Wrong vertex groups")
    if not names:
        return
    n = len(obj.data.vertices)
    masks = {name: np.zeros(n, bool) for name in expected}
    for i, vertex in enumerate(obj.data.vertices):
        for entry in vertex.groups:
            if entry.group not in names or entry.weight != 1.0:
                raise ValueError("Invalid vertex group weight or index")
            masks[names[entry.group]][i] = True
    for name, mask in masks.items():
        wanted = np.asarray(expected[name])
        if wanted.dtype != bool or not np.array_equal(mask, wanted):
            raise ValueError("Vertex group mask changed")


def _geometry(obj, expected, triangles, groups):
    if (
        obj.type != "MESH"
        or obj.parent
        or obj.constraints
        or obj.modifiers
        or obj.data.shape_keys
        or not np.array_equal(obj.matrix_basis, np.eye(4))
        or not np.array_equal(obj.matrix_world, np.eye(4))
    ):
        raise ValueError("Expected a static mesh with identity transforms")
    mesh = obj.data
    if (len(mesh.vertices), len(mesh.polygons), len(mesh.loops)) != (
        len(expected),
        len(triangles),
        triangles.size,
    ):
        raise ValueError("Mesh dimensions changed")
    sizes = np.empty(len(triangles), "i")
    mesh.polygons.foreach_get("loop_total", sizes)
    faces = np.empty(triangles.shape, "i")
    mesh.loops.foreach_get("vertex_index", faces.ravel())
    if not np.all(sizes == 3) or not np.array_equal(faces, triangles):
        raise ValueError("Triangle indexing or winding changed")
    vertices = np.empty_like(expected, order="C")
    mesh.vertices.foreach_get("co", vertices.ravel())
    if not np.array_equal(vertices, expected):
        raise ValueError("Vertex coordinates changed")
    if groups is not None:
        _groups(obj, groups)
    return vertices.astype(float) * 1000, faces


def _normals(points, faces):
    a, b, c = points[faces.T]
    return np.cross(b - a, c - a)


def readback(obj, deps, points_mm, triangles, *, groups=None):
    """Compare stored and evaluated meshes with the archive and return evaluated mm, faces.

    GOLD writes physical coordinates directly as float32 metres. Require exact
    equality at that precision and check for collapsed or reversed triangles.
    Pass groups as {name: boolean vertex mask} to check all binary groups, or
    {} to require none. The caller selects the object in the active view first.
    """
    points = np.asarray(points_mm)
    faces = np.asarray(triangles)
    if (
        points.ndim != 2
        or points.shape[1] != 3
        or points.dtype.kind not in "iuf"
        or not np.isfinite(points).all()
        or faces.ndim != 2
        or faces.shape[1] != 3
        or faces.dtype.kind not in "iu"
        or not faces.size
        or faces.min() < 0
        or faces.max() >= len(points)
    ):
        raise ValueError("Invalid reference coordinates or faces")
    try:
        with np.errstate(over="raise", invalid="raise"):
            points = points.astype(float, copy=False)
            expected = (points * 0.001).astype("f")
            _geometry(obj, expected, faces, groups)
            actual, indices = _geometry(obj.evaluated_get(deps), expected, faces, groups)
            if np.linalg.norm(actual - points, axis=1).max() > 0.0002:
                raise ValueError("Coordinate rounding exceeded the GOLD tolerance")
            for start in range(0, len(faces), 65536):
                block = faces[start : start + 65536]
                before, after = _normals(points, block), _normals(actual, block)
                if not np.all(np.einsum("ij,ij->i", before, after) > 0):
                    raise ValueError("Collapsed or reversed triangle")
    except FloatingPointError as exc:
        raise ValueError("Coordinate range exceeded") from exc
    return actual, indices
