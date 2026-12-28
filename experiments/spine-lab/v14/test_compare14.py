"""Tests with an analytic cuboid and a rendered cross section."""

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from compare14 import paired_review

from trasluz.bench.case import View
from trasluz.core.volume import Volume
from trasluz.fuse.register import Registration
from trasluz.mesh import TriangleMesh


def prism(width):
    corners = np.array([[-1, -1], [1, -1], [1, 1], [-1, 1]]) * width
    points = np.array([[x, y, z] for z in [-20, 20] for x, y in corners], dtype=float)
    faces = [[0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7]]
    for i in range(4):
        j = (i + 1) % 4
        faces.extend([[i, j, j + 4], [i, j + 4, i + 4]])
    return TriangleMesh(points, np.array(faces))


def picture(n=6):
    x, y, _ = np.indices((80, 80, n))
    inside = (np.abs(x - 39.5) < 20) & (np.abs(y - 39.5) < 20)
    affine = np.diag([0.5, 0.5, 3, 1])
    affine[:3, 3] = [-19.75, -19.75, -1.5 * (n - 1)]
    image = Volume((inside * 100).astype(np.float32), affine)
    return View("acquired", image, image.with_data(inside.astype("u1")), thickness_mm=2.0)


def pose(matrix=None, accepted=True):
    return Registration(np.eye(4) if matrix is None else matrix, accepted, "fixture", 0.2, 0, 0)


def test_stable_direction_and_known_thickness():
    obs = picture()
    a = paired_review(obs, pose(), prism(10), prism(11.6))
    b = paired_review(obs, pose(), prism(11.6), prism(10))
    assert a["result"] == "stable_sign_better"
    assert b["result"] == "stable_sign_worse"
    assert a["paired"]["difference"] == pytest.approx(-b["paired"]["difference"])
    assert a["stress"]["depth_mm"] == 0.5
    assert len(a["stress"]["by_pose"]) == 12
    assert len(a["stress"]["by_depth"]) == 2


def test_inconclusive_and_excluded():
    same = prism(10)
    assert paired_review(picture(), pose(), same, same)["result"] == "no_difference"
    assert paired_review(picture(2), pose(), same, same)["result"] == "too_little_to_judge"
    assert paired_review(picture(), pose(accepted=False), same, same) == {
        "result": "excluded_registration"
    }


def test_registered_translation_honoured():
    t = np.eye(4)
    t[2, 3] = 40
    assert paired_review(picture(), pose(t), prism(10), prism(11))["result"] == "no_paired_slices"


@pytest.mark.parametrize("scale", [-1.0, 1.1, np.nan])
def test_invalid_transform_rejected(scale):
    with pytest.raises(ValueError, match="rigid registration"):
        paired_review(picture(), pose(np.diag([scale, 1, 1, 1])), prism(10), prism(11))
