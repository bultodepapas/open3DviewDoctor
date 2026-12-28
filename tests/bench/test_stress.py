"""A ranking under what the registration does not know, on tubes with a known edge at 15 mm."""

import numpy as np
import pytest
from upright import picture, tube, two_series

from trasluz.bench.stress import FLOOR_MM, poses, stress
from trasluz.fuse.register import Registration

RADIUS = 15.0


def sharp(r, z):
    return np.where(r < RADIUS, 150.0, 50.0)


def test_a_gain_that_half_a_millimetre_undoes():
    """One tube lies where the edge is, the other 0.9 mm beside it. Moved by 0.5 mm towards the
    first, the second is 0.4 mm off and the first 0.5 mm: the ranking turns round. Moved by the
    least that is ever assumed, 0.4 mm, they are 0.4 and 0.5 mm off, and it does not."""
    right, beside = tube(RADIUS), tube(RADIUS, centre=(0.9, 0.0))
    unsure = stress(two_series(picture(sharp), disagreement_mm=0.5), "v2", right, beside)
    assert unsure.size_mm == 0.5 and unsure.size_from == "registration"
    assert unsure.difference > 0.1 and unsure.flips
    assert unsure.undone_by == ("shift_rows-",)
    sure = stress(two_series(picture(sharp), disagreement_mm=0.0), "v2", right, beside)
    assert sure.size_mm == FLOOR_MM == 0.4 and sure.size_from == "floor"
    assert sure.difference == unsure.difference and not sure.flips and sure.lowest() > 0


def test_a_gain_that_lasts():
    """The other tube is 1.6 mm too wide all round: no shift of 0.5 mm brings it to the edge."""
    case = two_series(picture(sharp), disagreement_mm=0.5)
    got = stress(case, "v2", tube(RADIUS), tube(RADIUS + 1.6))
    assert not got.flips and got.lowest() > 0.3
    # Six shifts, six turns, and two other depths kept apart from them.
    assert len(got.by_pose) == 12 and set(got.by_depth) == {"depth_-0.25", "depth_+0.25"}
    # The same two the other way round: a loss that lasts.
    lost = stress(case, "v2", tube(RADIUS + 1.6), tube(RADIUS))
    assert lost.difference == pytest.approx(-got.difference) and not lost.flips


def test_another_depth_in_the_slice_can_undo_a_gain():
    """A cone that widens by 0.5 mm for each mm of height, pictured at the middle of every slice.
    The other cone is 0.7 mm too narrow. A quarter of a 4 mm slice higher the right one is 0.5 mm
    too wide and the other 0.2 mm too narrow. A shift of 0.4 mm along the height changes
    the radii by 0.2 mm, and one within the slice moves both alike."""
    image = picture(lambda r, z: np.where(r < 18 + 0.5 * z, 150.0, 50.0))
    right = tube(lambda a, z: np.full(len(a), 18 + 0.5 * z), half=17)
    narrow = tube(lambda a, z: np.full(len(a), 17.3 + 0.5 * z), half=17)
    got = stress(two_series(image), "v2", right, narrow)
    assert got.difference > 0.1 and got.undone_by == ("depth_+0.25",)


def test_the_cut_follows_the_thickness_of_the_slice_and_not_the_gap():
    image, a, b = picture(sharp), tube(RADIUS), tube(RADIUS + 1.6)
    assert stress(two_series(image, thickness_mm=2.0), "v2", a, b).depth_mm == 0.5
    assert stress(two_series(image), "v2", a, b).depth_mm == 1.0  # not known: the interval of 4 mm


def test_a_turn_moves_the_far_ends_by_the_size_and_the_middle_not_at_all():
    points = np.random.default_rng(0).uniform(-1, 1, (4000, 3)) * [10, 10, 60] + [5, -3, 100]
    made = poses(points, 0.5, np.eye(3))
    assert len(made) == 12
    middle = (points.min(0) + points.max(0)) / 2
    for name, m in made.items():
        moved = np.linalg.norm(points @ m[:3, :3].T + m[:3, 3] - points, axis=1)
        if name.startswith("shift"):
            assert moved == pytest.approx(0.5)
        else:
            assert np.percentile(moved, 95) == pytest.approx(0.5, rel=1e-3)
            assert m[:3, :3] @ middle + m[:3, 3] == pytest.approx(middle)
            assert np.linalg.det(m[:3, :3]) == pytest.approx(1)


def test_a_series_that_did_not_register_says_nothing():
    case = two_series(picture(sharp))
    case._moved["v2"] = Registration(np.eye(4), False, "halves_disagree", 2.0, 0.0, 0.0)
    assert stress(case, "v2", tube(RADIUS), tube(RADIUS + 1.6)) is None
