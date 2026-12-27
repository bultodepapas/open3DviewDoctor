"""Finding a known pose again, and saying so when it cannot be found. Small phantoms, no real data."""

from __future__ import annotations

import numpy as np
import pytest

from trasluz.mesh import TriangleMesh
from trasluz.simulate import looks, project, radiograph, register
from trasluz.simulate.shapes import box, chiral, joined

PIXEL = 1.0


def body():
    """Blocks of different sizes: no turn and no shift makes it look like itself."""
    return [chiral((0, 0, 40)), box((-8, 4, -5), (30, 24, 20)), box((14, -10, -42), (22, 30, 16))]


def taken(meshes, pose, noise=0.03, seed=0, view="front"):
    points = np.concatenate([m.points for m in meshes])
    about = (points.min(axis=0) + points.max(axis=0)) / 2
    machine = project.standard_view(
        view, about, (230, 200), PIXEL, source_to_detector_mm=1150, centre_to_detector_mm=200
    )
    seen = machine.moved(pose.rotation, about, pose.shift_mm)
    image = project.thickness(joined(*meshes), seen)
    # A slope as from scatter, a bright marker in a corner, and noise.
    image = np.sqrt(image + 20) + np.linspace(0, 3, image.shape[1])
    image[4:14, 4:20] = image.max() * 2
    image += np.random.default_rng(seed).normal(0, noise * np.ptp(image), image.shape)
    return radiograph.Radiograph(image, PIXEL, 1150.0, True, None), seen, points


@pytest.fixture(scope="module")
def found():
    points = np.concatenate([m.points for m in body()])
    about = (points.min(axis=0) + points.max(axis=0)) / 2
    pose = register.Pose(np.array([4.0, -5.0, 3.0]), np.array([9.0, 0, -7.0]), about)
    x, seen, points = taken(body(), pose)
    return register.find_pose(x, body(), "front", turns_deg=(-6, 6)), x, seen, points


def test_a_known_pose_is_found_again(found):
    f, _, seen, points = found
    assert f.accepted, f.reasons
    a, share = seen.project(points)
    b, _ = f.view.project(points)
    assert (np.linalg.norm(a - b, axis=1) * PIXEL * share).mean() < 1.0


def test_the_outlines_lie_on_the_radiograph(found):
    f, x, _, _ = found
    mesh = body()[1]
    here = looks.shadow_numbers(x.image, f.view, mesh)
    assert here["edge_mean_mm"] < 1.2 < here["edge_mean_by_chance_mm"]


def test_another_body_is_refused():
    pose = register.Pose(np.zeros(3), np.zeros(3), np.zeros(3))
    x, _, _ = taken(body(), pose, noise=0.0)
    empty = radiograph.Radiograph(
        np.random.default_rng(1).normal(0, 1, x.image.shape), PIXEL, 1150.0, True, None
    )
    f = register.find_pose(empty, body(), "front", turns_deg=(0,))
    assert not f.accepted and f.reasons


def test_a_column_of_equal_blocks_is_ambiguous():
    """A spine one level further up looks nearly the same: then the answer is no answer."""
    column = [box((0, 0, z), (30, 24, 14)) for z in range(-60, 61, 20)]
    pose = register.Pose(np.zeros(3), np.zeros(3), np.zeros(3))
    x, _, _ = taken(column, pose)
    middle: list[TriangleMesh] = column[2:5]
    f = register.find_pose(x, middle, "front", turns_deg=(0,))
    assert "another_place_fits_as_well" in f.reasons
