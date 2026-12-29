"""Synthetic Blender collections. No scene files, Blender import or private inputs."""

from copy import deepcopy
from types import SimpleNamespace as Record

import numpy as np
import pytest
from inspect08 import check_drivers, check_visibility, readback

POINTS = np.array([[1, -3, 2], [2, -1, 1], [4, -3, 1], [2, -1, 3]], float)
FACES = np.array([[0, 2, 1], [0, 1, 3]], "i")
GROUPS = {"Trial": np.array([True, False, True, False])}


class Collection(list):
    def __init__(self, field, data):
        super().__init__(Record(groups=[]) for _ in data)
        self.field, self.data = field, data

    def foreach_get(self, field, out):
        assert field == self.field and out.dtype == self.data.dtype
        out[:] = self.data.ravel()


def surface(points=POINTS):
    vertices = Collection("co", (points / 1000).astype("f"))
    for i in np.flatnonzero(GROUPS["Trial"]):
        vertices[i].groups.append(Record(group=0, weight=1.0))
    mesh = Record(
        vertices=vertices,
        polygons=Collection("loop_total", np.array([3, 3], "i")),
        loops=Collection("vertex_index", FACES.ravel().copy()),
        shape_keys=None,
    )
    obj = Record(
        type="MESH",
        data=mesh,
        matrix_basis=np.eye(4),
        matrix_world=np.eye(4),
        vertex_groups=[Record(index=0, name="Trial")],
        parent=None,
        constraints=[],
        modifiers=[],
    )
    evaluated = deepcopy(obj)
    obj.evaluated_get = lambda deps: evaluated
    return obj


def test_returns_evaluated_coordinates_at_blender_precision():
    obj = surface()
    v, f = readback(obj, None, POINTS, FACES, groups=GROUPS)
    np.testing.assert_array_equal(v, (POINTS / 1000).astype("f").astype(float) * 1000)
    assert v.dtype == np.float64 and not np.array_equal(v, POINTS)
    np.testing.assert_array_equal(f, FACES)


@pytest.mark.parametrize("source", [True, False])
def test_rejects_one_ulp_changes_in_stored_or_evaluated_mesh(source):
    obj = surface()
    target = obj if source else obj.evaluated_get(None)
    v = target.data.vertices.data
    v[0, 0] = np.nextafter(v[0, 0], np.float32(1.0))
    with pytest.raises(ValueError, match="coordinates"):
        readback(obj, None, POINTS, FACES)


@pytest.mark.parametrize("fault", ["translation", "modifier", "winding", "order", "sizes", "nan"])
def test_evaluated_geometry_faults(fault):
    obj = surface()
    target = obj.evaluated_get(None)
    mesh = target.data
    if fault == "translation":
        target.matrix_world[0, 3] = 1e-12
    if fault == "modifier":
        target.modifiers.append(Record())
    if fault == "winding":
        mesh.loops.data[:3] = FACES[0, ::-1]
    if fault == "order":
        mesh.loops.data[:] = FACES[::-1].ravel()
    if fault == "sizes":
        mesh.polygons.data[:] = [2, 4]
    if fault == "nan":
        mesh.vertices.data[0, 0] = np.nan
    with pytest.raises(ValueError):
        readback(obj, None, POINTS, FACES)


def test_invalid_source_and_rounding_collapse():
    points = POINTS.copy()
    points[2] = points[0] + [1e-12, 0, 0]
    with pytest.raises(ValueError, match="Collapsed"):
        readback(surface(points), None, points, FACES)
    for points in (POINTS * 1e300, POINTS * np.inf, POINTS.T):
        with pytest.raises(ValueError):
            readback(surface(), None, points, FACES)
    for faces in (FACES.astype(float), FACES - 1, FACES + 1, FACES[:0]):
        with pytest.raises(ValueError):
            readback(surface(), None, POINTS, faces)


def test_binary_groups():
    obj = surface()
    for groups in ({}, {"Trial": ~GROUPS["Trial"]}, {"Trial": GROUPS["Trial"].astype(int)}):
        with pytest.raises(ValueError, match="group"):
            readback(obj, None, POINTS, FACES, groups=groups)
    obj.evaluated_get(None).data.vertices[0].groups[0].weight = 0.5
    with pytest.raises(ValueError, match="weight"):
        readback(obj, None, POINTS, FACES, groups=GROUPS)


def test_viewport_and_render_visibility():
    obj = Record(
        visible_get=lambda: True, hide_viewport=False, hide_render=False, visible_camera=True
    )
    check_visibility(obj, True)
    for prop in ("hide_viewport", "hide_render", "visible_camera"):
        broken = deepcopy(obj)
        setattr(broken, prop, not getattr(obj, prop))
        with pytest.raises(ValueError, match="visibility"):
            check_visibility(broken, True)
    obj.hide_render = obj.hide_viewport = True
    with pytest.raises(ValueError, match="visibility"):
        check_visibility(obj, False)
    obj.visible_get = lambda: False
    check_visibility(obj, False)


def test_visibility_driver_contract():
    scene = {"Layer": 0, "Card": 0}
    curves = []
    for field in ("hide_viewport", "hide_render"):
        target = Record(id_type="SCENE", id=scene, data_path='["Layer"]')
        var = Record(type="SINGLE_PROP", name="setting", targets=[target])
        driver = Record(
            type="SCRIPTED",
            variables=[var],
            expression="setting != 0",
            is_simple_expression=True,
            is_valid=True,
        )
        curves.append(Record(data_path=field, driver=driver, is_valid=True, mute=False))
    obj = Record(animation_data=Record(drivers=curves, action=None, nla_tracks=[]))
    check_drivers(obj, scene)
    for owner, attr, value in (
        (curves[0], "mute", True),
        (curves[0], "data_path", "location"),
        (driver, "is_simple_expression", False),
        (driver, "expression", "setting == 0"),
        (target, "id", {}),
        (target, "data_path", '["Card"]'),
        (target, "data_path", '["Missing"]'),
    ):
        previous = getattr(owner, attr)
        setattr(owner, attr, value)
        with pytest.raises(ValueError):
            check_drivers(obj, scene)
        setattr(owner, attr, previous)
