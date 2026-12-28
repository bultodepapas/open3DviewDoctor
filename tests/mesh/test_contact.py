"""Contact between closed surfaces whose shapes, and so whose overlaps, are known by construction."""

import numpy as np
import pytest

from trasluz.mesh import TriangleMesh
from trasluz.mesh.contact import contact, self_crossings
from trasluz.simulate.shapes import ball, box, joined


def lens(centre, radius: float, half_height: float, n: int = 40) -> TriangleMesh:
    """An upright round slab with flat ends: a vertebral body or a disc, seen from afar."""
    angle = np.arange(n) * 2 * np.pi / n
    ring = np.column_stack([radius * np.cos(angle), radius * np.sin(angle)])
    points = np.concatenate(
        [np.column_stack([ring, np.full(n, z)]) for z in (-half_height, half_height)]
        + [[[0, 0, -half_height], [0, 0, half_height]]]
    )
    j, k = np.arange(n), (np.arange(n) + 1) % n
    foot, head = np.full(n, 2 * n), np.full(n, 2 * n + 1)
    triangles = np.concatenate(
        [np.column_stack(x) for x in ((j, k, n + k), (j, n + k, n + j), (foot, k, j), (head, n + j, n + k))]
    )
    return TriangleMesh(points + np.asarray(centre, float), triangles)


def test_two_overlapping_boxes():
    # They share [8, 10] x [2, 10] x [3, 10]: no spot of either is deeper than the 2 mm across it.
    got = contact(box((5, 5, 5), (10, 10, 10)), box((13, 7, 8), (10, 10, 10)))
    assert got.crossings > 0 and got.overlap
    assert got.depth_mm == pytest.approx(2.0, abs=1e-6) and got.gap_mm == 0
    assert np.all(np.array(got.deepest_at) >= [8 - 1e-9, 2, 3]) and np.all(np.array(got.deepest_at) <= 10 + 1e-9)
    # Every crossing lies on the outline of the shared block.
    low, high = np.array([8, 2, 3]), np.array([10, 10, 10])
    assert np.all(got.crossing_at >= low - 1e-6) and np.all(got.crossing_at <= high + 1e-6)
    assert (got.first_inside_second, got.second_inside_first) == (0, 0)


def test_boxes_on_one_grid_overlap_although_no_triangle_passes_through_another():
    got = contact(box((5, 5, 5), (10, 10, 10)), box((11, 5, 5), (10, 10, 10)))
    assert got.depth_mm == pytest.approx(4.0, abs=1e-6) and got.overlap


def test_a_ball_within_a_ball_is_inside_and_crosses_nothing():
    small, large = ball((1, 0, 0), 4), ball((0, 0, 0), 10)
    got = contact(small, large)
    assert got.crossings == 0 and got.first_inside_second == 1 and got.second_inside_first == 0
    # The spot of the small ball nearest to the middle lies 3 mm from it on the far side: 10 - 3.
    assert got.depth_mm == pytest.approx(7.0, abs=0.1) and got.overlap
    assert contact(large, small).second_inside_first == 1


def test_two_surfaces_that_nearly_coincide_still_cross():
    got = contact(ball((0, 0, 0), 10), ball((0.3, 0, 0), 10))
    assert got.crossings > 0 and got.depth_mm == pytest.approx(0.3, abs=0.02)
    assert abs(got.crossing_at[:, 0] - 0.15).max() < 0.5  # on the circle halfway between them


def test_one_part_of_a_surface_inside_another_is_counted():
    three = joined(ball((0, 0, 0), 3), ball((40, 0, 0), 3), ball((9, 0, 0), 3))
    got = contact(three, ball((0, 0, 0), 10))
    assert got.first_inside_second == 1  # the second is far away, and the third passes through
    assert got.crossings > 0


def test_boxes_that_only_touch_do_not_overlap():
    first = box((0, 0, 0), (10, 10, 10))
    for second in (box((0, 0, 10), (10, 10, 10)), box((2, 3, 10), (4, 4, 10)), box((10, 10, 10), (10, 10, 10))):
        got = contact(first, second)
        assert got.crossings == 0 and got.depth_mm == 0 and not got.overlap
        assert got.gap_mm == pytest.approx(0, abs=1e-9)
        assert got.first_inside_second == got.second_inside_first == 0


@pytest.mark.parametrize("gap", [1.2, 0.3])
def test_a_vertebra_and_the_disc_below_it_are_as_far_apart_as_they_were_drawn(gap):
    body, disc = lens((0, 0, 0), 20, 13), lens((1, 0, -13 - gap - 4), 21, 4)
    got = contact(body, disc)
    assert got.gap_mm == pytest.approx(gap, abs=1e-6) and not got.overlap
    assert -13 - gap - 1e-6 <= got.nearest_at[2] <= -13 + 1e-6
    pressed = contact(body, lens((1, 0, -13 + gap - 4), 21, 4))
    assert pressed.depth_mm == pytest.approx(gap, abs=1e-6) and pressed.crossings > 0


def test_an_open_or_inverted_surface_is_refused():
    whole = box((0, 0, 0), (10, 10, 10))
    for wrong in (TriangleMesh(whole.points, whole.triangles[1:]), TriangleMesh(whole.points, whole.triangles[:, ::-1])):
        with pytest.raises(ValueError, match="closed"):
            contact(whole, wrong)


# -- one surface against itself ----------------------------------------------------------------


def test_a_fold_between_triangles_that_share_a_corner_is_found():
    points = np.array([[0, 0, 0], [10, -5, 0], [10, 5, 0], [10, 0, -5], [10, 0, 5]], float)
    # Both leave the corner 0 along the same direction, one flat and one upright: they pass
    # through one another from that corner on.
    crossed = TriangleMesh(points, [[0, 1, 2], [0, 3, 4]])
    assert self_crossings(crossed).tolist() == [[0, 1]]
    # The upright one turned to the other side: they meet in the corner and nowhere else.
    points[3:, 0] = -10
    assert not len(self_crossings(TriangleMesh(points, [[0, 1, 2], [0, 3, 4]])))


def test_a_triangle_folded_flat_onto_its_neighbour_is_found():
    points = np.array([[0, 0, 0], [10, 0, 0], [5, 8, 0], [5, 6, 0], [5, -6, 0], [5, 6, 3]], float)
    assert len(self_crossings(TriangleMesh(points, [[0, 1, 2], [1, 0, 3]]))) == 1
    for open_ in (4, 5):  # lying flat beside it, and standing up from it
        assert not len(self_crossings(TriangleMesh(points, [[0, 1, 2], [1, 0, open_]])))


def test_a_sound_surface_does_not_cross_itself_and_a_pushed_corner_does():
    sound = ball((0, 0, 0), 10, 24)
    assert not len(self_crossings(sound))
    pushed = sound.points.copy()
    pushed[-2] = [0, 0, -14]  # the upper pole, through the lower side
    got = self_crossings(TriangleMesh(pushed, sound.triangles))
    top = np.flatnonzero((sound.triangles == len(pushed) - 2).any(1))
    assert len(got) and np.isin(got, top).any(1).all()
