"""Independent cross-checks on invented geometry and metric records."""

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bench_prompts import BASE, oracle
from cuts import intersect
from review_agent import calibrated, coverage, matched
from stage6 import plane_grid
from stress import compare, stability

from trasluz.core.volume import Volume
from trasluz.mesh import TriangleMesh, to_polydata


def stack():
    direction = np.array([[0.0, -1.0, 0.0], [0.6, 0.0, -0.8], [0.8, 0.0, 0.6]])
    a = np.eye(4)
    a[:3, :3] = direction * np.array([0.5, 0.4, 5.0])
    a[:3, 3] = [-23, 21, 5]
    return Volume(np.zeros((60, 80, 3)), a)


def test_oblique_affine():
    m = np.eye(4)
    m[:3, :3] = [[0.0, 0.0, -1.0], [0.0, 1.0, 0.0], [1.0, 0.0, 0.0]]
    m[:3, 3] = [-5, 1, 7]
    image = stack()
    a = plane_grid(image, m)
    p = np.array([3.2, 21.0, 1.0, 1.0])
    np.testing.assert_allclose((m @ a @ p)[:3], image.index_to_patient(p[:3]))
    m[2, 0] = -1
    with pytest.raises(ValueError):
        plane_grid(image, m)


@pytest.mark.parametrize(
    "pixel,status",
    [
        ([10.0, 23.0, 0.0], "covered"),
        ([12.0, 1.0, 0.2], "covered"),
        ([1, 2, 0.41], "gap"),
        ([61, 3, 0], "outside_field"),
    ],
)
def test_gap_is_not_a_slice(pixel, status):
    image = stack()
    row = {"matrix": image.affine, "key": "ax9", "thickness": 4.0, "size": [60, 80]}
    v = coverage([row], image.index_to_patient(pixel))["axial"]
    assert v["status"] == status
    if status == "covered":
        np.testing.assert_allclose(v["pixel_zero_based"], pixel[:2])
    else:
        assert "plane" not in v


def test_physical_section():
    a = stack().affine
    pts = np.array([[0, 0, -1], [1, 0, -1], [0, 1, -1], [0, 0, 1.0]]) @ a[:3, :3].T + a[:3, 3]
    mesh = TriangleMesh(pts, [[0, 2, 1], [0, 1, 3], [1, 2, 3], [2, 0, 3]])
    contour = np.vstack(list(intersect(to_polydata(mesh), a)))
    q = (contour - a[:3, 3]) @ np.linalg.inv(a[:3, :3]).T
    np.testing.assert_allclose(q[:, 2], 0, atol=1.0e-5)
    np.testing.assert_allclose(q.max(0)[:2], [0.5, 0.5], atol=1e-5)


def test_common_planes():
    v = np.array([20.0, 10.0, 8.0, 6.0, 2.0])
    rows = compare(
        {"v5": {"item": [{0: v, 1: v * 2}, {1: v}]}, "edit": {"item": [{1: v, 2: v}, {1: v}]}}
    )
    assert rows["item"]["planes_zero_based"] == [1]
    assert rows["item"]["metrics"]["edit"][0]["on_edge"] == pytest.approx(0.3)
    assert compare({"v5": {"part": [{0: v}]}, "edit": {"part": [{1: v}]}}) == {}


def test_no_tie_is_a_win():
    assert stability([0.03, -0.01, 0.02])["sign_change"]
    assert not stability([0.03, 0.00, 0.02])["sign_change"]
    with pytest.raises(ValueError):
        stability([0.2, float("nan")])
    assert oracle({**BASE, "min_delta_pp": [0.03, 0.0]}) == "hold"


@pytest.mark.parametrize(
    "record,expected",
    [
        ({"calibrated": False, "partial": True}, "reject"),
        ({"motion_max_mm": 0.18}, "advance"),
        ({"motion_max_mm": 0.18001}, "reject"),
        ({"fitting_overlap": True}, "hold"),
        ({"required_series": 3}, "hold"),
        ({"topology_ok": False}, "reject"),
        ({"min_margin_over_offset_pp": [1.0, -0.03]}, "hold"),
    ],
)
def test_precedence(record, expected):
    assert oracle({**BASE, **record}) == expected


def test_repeat_calibration():
    grid = {"planes": 1, "max_vertex_mm": 0.0002, "max_card_mm": 0.0001}
    assert calibrated(grid, [{}])
    assert not calibrated(grid, [{}, {}])
    assert not calibrated({**grid, "max_card_mm": 0.001}, [{}])
    assert not calibrated({**grid, "max_vertex_mm": np.nan}, [{}])


def test_plane_and_pose_completeness():
    part = {"planes_zero_based": [2], "metrics": {"base": [{}], "edit": [{}]}}
    rows = {"parts": {"a": part}}
    tags = {"base", "edit"}
    assert matched(rows, tags, [[0, 0, 0]], {1, 2})
    assert not matched(rows, tags, [[0, 0, 0]], {0, 1})
    assert not matched(rows, tags, [[0, 0, 0], [0.5, 0, 0]], {2})
    assert not matched(rows, tags | {"other"}, [[0, 0, 0]], {2})
    assert not matched({}, tags, [[0, 0, 0]], {2})


def test_invalid_measurements_never_advance():
    assert oracle({**BASE, "motion_max_mm": np.nan}) == "reject"
    assert oracle({**BASE, "min_delta_pp": [1.0, np.nan]}) == "hold"
