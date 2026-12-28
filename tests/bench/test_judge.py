"""The section judge against images whose edges are drawn by a formula."""

import numpy as np
import pytest
from upright import INTERVAL, SLICES, picture, tube, two_series

from trasluz.bench.judge import (
    NEIGHBOURHOOD_EDGE,
    Judge,
    Reading,
    compare,
    mean_and_spread,
    read_slices,
)
from trasluz.bench.score import witness
from trasluz.mesh import TriangleMesh

RADIUS = 15.0


def dark_outside(r, z):
    return np.where(r < RADIUS, 150.0, 50.0)


def read(image, mesh, judge=NEIGHBOURHOOD_EDGE, **how):
    return read_slices(two_series(image).view("v2"), mesh, np.eye(4), judge, **how)


def net(scores) -> float:
    return mean_and_spread(
        np.array([s.net for s in scores.values()]), np.array([s.length_mm for s in scores.values()])
    )[0]


def subdivided(mesh: TriangleMesh, some: np.ndarray) -> TriangleMesh:
    """The same surface: a point put at a random spot of each chosen triangle."""
    share = np.random.default_rng(0).dirichlet([2, 2, 2], len(some))
    new = np.einsum("tc,tcx->tx", share, mesh.points[mesh.triangles[some]])
    a, b, c = mesh.triangles[some].T
    m = len(mesh.points) + np.arange(len(some))
    kept = np.delete(mesh.triangles, some, axis=0)
    return TriangleMesh(
        np.concatenate([mesh.points, new]),
        np.concatenate([kept, *(np.column_stack(x) for x in ((a, b, m), (b, c, m), (c, a, m)))]),
    )


def renumbered(mesh: TriangleMesh) -> TriangleMesh:
    """The same surface, its points and triangles in another order, so that lines start elsewhere."""
    rng = np.random.default_rng(5)
    order = rng.permutation(len(mesh.points))
    new = np.empty(len(order), int)
    new[order] = np.arange(len(order))
    return TriangleMesh(mesh.points[order], new[rng.permutation(mesh.triangles)])


# -- millimetres count, not triangles ----------------------------------------------------------


@pytest.mark.parametrize("dense_side", ["on the edge", "off the edge"])
def test_a_side_with_six_times_the_triangles_counts_no_more(dense_side):
    """Half of the tube lies on the edge, half 2 mm inside it. By length the first half is a little
    more than half: 15 pi mm against 13 pi mm and the two steps between them."""
    many, few = np.linspace(0, np.pi, 241)[:-1], np.linspace(0, np.pi, 41)[:-1]
    first, second = (many, few) if dense_side == "on the edge" else (few, many)
    angle = np.concatenate([first, second + np.pi])
    radius = np.where(angle < np.pi - 1e-9, RADIUS, RADIUS - 2)
    half = tube(lambda a, z: radius, angles=angle)
    corners = radius[:, None] * np.column_stack([np.cos(angle), np.sin(angle)])
    pieces = np.linalg.norm(corners - np.roll(corners, -1, axis=0), axis=1)
    on = (radius == RADIUS) & (np.roll(radius, -1) == RADIUS)
    truth = pieces[on].sum() / pieces.sum()
    assert 0.49 < truth < 0.53
    for s in read(picture(dark_outside), half).values():
        assert s.here == pytest.approx(truth, abs=0.03)
        assert s.length_mm == pytest.approx(pieces.sum(), abs=1e-3)


def test_retriangulating_a_surface_leaves_its_score_alone():
    """Noise of a retriangulation, from where along the line the profiles start: below 0.01."""
    rough = np.random.default_rng(1).normal(0, 0.4, 97)
    mesh = tube(lambda a, z: RADIUS + 0.7 * np.sin(3 * a) + 0.3 * rough[np.rint(a / (2 * np.pi) * 96).astype(int)])
    image = picture(dark_outside)
    plain = read(image, mesh)
    one_side = np.flatnonzero(mesh.points[mesh.triangles][:, :, 0].mean(1) > 0)
    again = read(image, renumbered(subdivided(subdivided(mesh, one_side), one_side)))
    assert set(again) == set(plain) and 0.1 < net(plain) < 0.95
    assert net(again) == pytest.approx(net(plain), abs=0.01)
    got = compare(again, plain)
    assert got.says == "no_difference" and abs(got.difference) < 0.01


# -- the slice is the unit -----------------------------------------------------------------------


def test_the_spread_covers_the_scatter_of_repeated_series():
    """Forty series of one phantom, each slice off its place by 0.6 mm (standard deviation, both
    ways). How much a number scatters over the series is what its spread is meant to say. With 40
    series a standard deviation is known to about 11 %; three times that is allowed."""
    rng, right, wide = np.random.default_rng(0), tube(RADIUS), tube(RADIUS + 0.8)
    alone, paired, said_alone, said_paired, covered = [], [], [], [], 0
    for _ in range(40):
        image = picture(dark_outside, rng.normal(0, 0.6, (SLICES, 2)))
        a, b = read(image, right), read(image, wide)
        mean, spread = mean_and_spread(np.array([s.net for s in a.values()]), np.array([s.length_mm for s in a.values()]))
        got = compare(a, b)
        alone.append(mean)
        said_alone.append(spread)
        paired.append(got.difference)
        said_paired.append(got.spread)
    assert np.mean(said_alone) == pytest.approx(np.std(alone, ddof=1), rel=0.33)
    assert np.mean(said_paired) == pytest.approx(np.std(paired, ddof=1), rel=0.33)
    # 95 % limits hold the mean of all series in about 38 of 40; fewer than 34 would be a fault.
    covered = sum(abs(d - np.mean(paired)) <= 2.1 * s for d, s in zip(paired, said_paired, strict=True))
    assert covered >= 34


def test_few_slices_need_a_larger_difference():
    def scores(values):
        from trasluz.bench.judge import SliceScore

        return {n + 1: SliceScore(50.0, v, 0.0, None) for n, v in enumerate(values)}

    base = scores([0.0] * 12)
    # The same scatter: +-0.1 around 0.1. Its standard error is s / sqrt(n).
    three, twelve = compare(scores([0.0, 0.1, 0.2]), base), compare(scores([0.0, 0.1, 0.2] * 4), base)
    assert three.spread == pytest.approx(0.1 / np.sqrt(3))
    assert three.counts_from == pytest.approx(4.303 * three.spread, rel=1e-3) and three.says == "no_difference"
    assert twelve.counts_from == pytest.approx(2.201 * twelve.spread, rel=1e-3) and twelve.says == "better"
    assert compare(scores([0.3, 0.3]), base).says == "too_little_to_judge"
    assert compare({}, base) is None


# -- matched slices --------------------------------------------------------------------------------


def test_surfaces_are_compared_on_the_slices_that_both_reach():
    """The edge is there up to 20 mm from the middle and gone beyond. A long tube and a short one
    are equally right where both are; only the long one goes on into nothing."""
    image = picture(lambda r, z: dark_outside(r, z) if abs(z) < 20 else np.full_like(r, 100.0))
    long, short = read(image, tube(RADIUS, half=43)), read(image, tube(RADIUS, half=19))
    # Slices lie at odd multiples of 2 mm: 10 of them within 19 mm, 22 within 43 mm.
    assert (len(short), len(long)) == (10, 22)
    assert net(long) < net(short) - 0.3
    got = compare(long, short)
    assert got.slices == 10 and got.difference == pytest.approx(0, abs=1e-9)
    assert got.length_lost_pct == pytest.approx((100 * 12 / 22, 0), abs=0.1)
    assert len(got.slices_of_one_only) == 12


def test_halves_and_heights():
    image, mesh = picture(dark_outside), tube(RADIUS, half=43)
    even, odd = read(image, mesh, half=0), read(image, mesh, half=1)
    assert all(n % 2 == 1 for n in even) and all(n % 2 == 0 for n in odd)  # numbers count from 1
    assert len(even) == len(odd) == 11
    # Cut half an interval higher, the top of the tube (43 mm) is met 2 mm sooner: at 42, not at 44.
    cone = tube(lambda a, z: np.full(len(a), RADIUS + z / 10), half=43)
    low, high = (read(image, cone, height=h) for h in (-0.25, 0.25))
    both = sorted(set(low) & set(high))
    # Between the two cuts lie 2 mm, so 0.2 mm of radius: 2 pi 0.2 mm of length.
    grown = np.mean([high[n].length_mm - low[n].length_mm for n in both])
    assert grown == pytest.approx(2 * np.pi * 0.5 * INTERVAL / 10, abs=0.02)


# -- the decision can be exchanged ------------------------------------------------------------------


@pytest.mark.parametrize("axis", [0, 1, 2])
def test_a_judge_gets_every_profile_of_a_slice_from_inside_to_outside(axis):
    """Whatever way the axes of the series turn. The tube is bright inside and dark outside."""
    from trasluz.bench import View
    from trasluz.core.volume import Volume

    image = picture(dark_outside)
    order = np.roll([0, 1, 2], axis)
    turned = Volume(np.transpose(image.data, order), image.affine[:, [*order, 3]])
    view = View("v", turned, turned.with_data(np.zeros(turned.shape, np.uint8)))
    seen = []

    def look(p):
        seen.append(p)
        inside, outside = p.values[:, :5].mean(1), p.values[:, -5:].mean(1)
        return Reading((inside > outside + 50).astype(float), np.zeros(len(p.spots)))

    got = read_slices(view, tube(RADIUS), np.eye(4), Judge("bright inside", look))
    assert len(got) == len(seen) == 20 and all(s.here == 1 for s in got.values())
    for p in seen:
        assert p.t[len(p.t) // 2] == 0 and p.values.shape == (len(p.spots), len(p.t) + 1)
        assert p.slope.shape == (len(p.spots), len(p.t))
        assert p.length_mm.sum() == pytest.approx(2 * np.pi * RADIUS, rel=0.01)


def test_the_witness_uses_the_judge_it_is_given():
    case = two_series(picture(dark_outside))
    ever = Judge("always", lambda p: Reading(np.ones(len(p.spots)), np.full(len(p.spots), 0.25)))
    got = witness(case, "v2", tube(RADIUS), "judge", judge=ever)
    assert (got.on_edge, got.by_chance, got.net, got.spread) == pytest.approx((1, 0.25, 0.75, 0))
    assert witness(case, "v2", tube(RADIUS, half=3), "judge") is None  # two slices say nothing


# -- what the judge of today does not know: whose edge it is ------------------------------------------
# Both images come from docs/research/15-spine-lab-review.md. A judge that passes them turns the
# mark into a failure, so that it is taken away.


@pytest.mark.xfail(strict=True, reason="the edge taken is the strongest near the line, also a neighbour's")
def test_a_neighbours_stronger_edge_does_not_beat_the_structures_own():
    """The structure ends at 15 mm with a faint edge; a neighbour's strong edge follows at 17 mm."""
    image = picture(lambda r, z: 100 + 30.0 * (r > 15) + 100.0 * (r > 17))
    assert compare(read(image, tube(15)), read(image, tube(17))).says == "better"


@pytest.mark.xfail(strict=True, reason="the direction of the edge is read around the line, so either side of a rim will do")
def test_the_two_sides_of_a_dark_rim_are_told_apart():
    """Bright marrow up to 15 mm and a dark shell up to 16.5 mm, as compact bone gives. The bone
    ends at the outer side."""
    image = picture(lambda r, z: np.where((r > 15) & (r < 16.5), 20.0, 150.0))
    assert compare(read(image, tube(16.5)), read(image, tube(15))).says == "better"
