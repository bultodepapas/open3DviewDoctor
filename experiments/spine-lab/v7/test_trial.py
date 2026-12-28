"""Check registration-sensitive ranking, anatomical fallback and paired sections on synthetic shapes."""

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from planes7 import compare_paths, contours, intersect
from trial import decisions, partition, recommend

from trasluz.mesh import to_polydata
from trasluz.simulate.section import Plane
from trasluz.simulate.shapes import ball


def test_no_canal_no_split():
    x, y, z = np.mgrid[-8:9, -11:6, -5:6].reshape(3, -1)
    own = np.column_stack([x, y, z])
    assert partition(own, np.zeros((0, 3)), own) is None
    canal = np.mgrid[-2:3, -1:3, -4:5].reshape(3, -1).T
    front = partition(own, canal, own)
    assert front is not None
    assert np.all(front[y < -4]) and not np.any(front[y > 3])
    assert partition(own, canal + [6, 0, 0], own) is None


@pytest.mark.parametrize("sign", [-1, 1])
def test_two_cutters_agree(sign):
    angle = 0.47
    c, s = np.cos(angle), np.sin(angle)
    a = np.eye(4)
    a[:3, :3] = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]]) @ np.diag([0.6, sign * 0.57, 4.2])
    a[:3, 3] = [0.37, 1.3, -1.01]
    plane = Plane(np.empty((64, 64)), a, 3.5)
    shape = ball([1, 0.2, -0.5], 6)
    lines = [plane.place(line) for line in contours(shape, plane)]
    vtk = list(intersect(to_polydata(shape), a))
    length, gap = compare_paths(lines, vtk)
    assert length < 1e-3 and gap < 1e-3
    with pytest.raises(ValueError, match="Missing section"):
        compare_paths(lines, [])


def test_cannot_nominate_collision_or_geometry_failure():
    summary = {k: {"delta_vs_v5": {"nominal": 1.0, "low": 0.3}} for k in "abc"}
    safe = {k: {"safe": k != "a"} for k in "abc"}
    preflight = {k: {"passed": k != "b"} for k in "abc"}
    assert decisions(summary, safe, preflight) == ("c", {"c": 0.65})
    preflight["c"]["passed"] = False
    with pytest.raises(ValueError):
        decisions(summary, safe, preflight)


@pytest.mark.parametrize(
    "low,expected", [(0.0, "hold"), (-0.1, "hold"), (float("nan"), "hold"), (0.02, "review")]
)
def test_two_checks_at_all_poses(low, expected):
    advantage = {"advantage": {"low": 0.03}, "delta_vs_v5": {"low": low}}
    row = {"parts": {"x": {}}, "summary": {"v7": advantage}}
    assert recommend({"stir": row, "ax9": row}, {"stir", "ax9"}) == expected
    assert recommend({"stir": row}, {"stir"}) == "hold"
    assert recommend({"stir": row}, {"stir", "ax9"}) == "hold"
    advantage["advantage"]["low"] = 0
    assert recommend({"stir": row, "ax9": row}, {"stir", "ax9"}) == "hold"
