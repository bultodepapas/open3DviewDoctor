import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ortho_core as oc
import ortho_cross as ox
import ortho_dicom as od
import ortho_exams as oe
import ortho_phantom as ph
import ortho_union as ou

EXTENT = (32.0, 40.0, 28.0)


@pytest.fixture(scope="module")
def exams():
    """Two exams of one scene. The second reaches further to one side and is 1.5 times brighter."""
    truth, first = ph.session(5, motion=0.0, shade=0.0, extent=EXTENT)
    second = [
        ph.acquire(
            truth, facing, extent=EXTENT, centre=(10.0, 0.0, 0.0), gain=1.5, seed=20 + n, name=name
        )[0]
        for n, (facing, name) in enumerate((("coronal", "cor"), ("sagittal", "sag")))
    ]
    return ou.renamed({s.name: s for s in first[:2]}, "A") | ou.renamed(
        {s.name: s for s in second}, "B"
    )


def test_planes_of_one_series_split_into_evenly_spaced_groups():
    flat = [1.0, 0.0, 0.0, 0.0, 1.0, 0.0]
    tilted = [1.0, 0.0, 0.0, 0.0, 0.8, 0.6]
    items = [(flat, [0.0, 0.0, 4.0 * k], f"low {k}") for k in (2, 0, 1, 3)]
    items += [(flat, [0.0, 0.0, 60.0 + 4.0 * k], f"high {k}") for k in range(3)]
    items += [(tilted, [0.0, 0.0, 30.0 + 5.0 * k], f"tilted {k}") for k in range(4)]
    items += [(flat, [0.0, 0.0, 200.0], "single")]
    groups = od.split(items)
    assert [[m[2] for m in g] for g in groups] == [
        [f"low {k}" for k in range(4)],
        [f"tilted {k}" for k in range(4)],
        [f"high {k}" for k in range(3)],
    ]


def test_scanner_geometry_becomes_an_index_to_millimetre_matrix():
    # Columns run to the back, rows run to the feet, planes step to the left.
    orientation = [0.0, 1.0, 0.0, 0.0, 0.0, -1.0]
    positions = [[-10.0 + 4.4 * k, 5.0, 80.0] for k in range(6)]
    a = od.affine_of(orientation, (0.5, 0.7), positions)
    np.testing.assert_allclose(a @ [0, 0, 0, 1], [-10.0, 5.0, 80.0, 1.0])
    np.testing.assert_allclose(a @ [10, 0, 0, 1], [-10.0, 5.0, 75.0, 1.0])
    np.testing.assert_allclose(a @ [0, 10, 0, 1], [-10.0, 12.0, 80.0, 1.0])
    np.testing.assert_allclose(a @ [0, 0, 5, 1], [12.0, 5.0, 80.0, 1.0])
    assert od.facing(a[:3, 2]) == "sag"
    assert od.contrast_of("T2 TSE SAG") == "T2"
    assert od.contrast_of("COR STIR") == "STIR"


def test_only_stacks_at_an_angle_share_bars(exams):
    assert ox.crosses(exams["A/sag"], exams["A/cor"])
    assert not ox.crosses(exams["A/sag"], exams["B/sag"])
    assert len(ou.bar_table([exams["A/sag"]], [exams["B/sag"]])) == 0


def test_coarse_search_finds_a_second_exam_lying_elsewhere(exams):
    fixed = exams["A/sag"]
    centre = ou.corners(fixed).mean(axis=0)
    posture = oc.rigid([np.radians(5.0), 0.0, 0.0, 3.0, -4.0, 2.0], centre)
    found, score, share = ou.coarse(
        fixed, fixed.moved(posture), pitch=2.0, tilts=(-5, 0, 5), turns=(0,)
    )
    left = found @ posture
    assert score > 0.9
    assert share > 0.8
    assert np.abs(left[:3, :3] - np.eye(3)).max() < 1e-6
    assert np.linalg.norm(left[:3, 3]) < 2.0


def test_bars_refine_a_rigid_move_and_fall_when_it_is_wrong(exams):
    fixed = [exams["A/sag"]]
    moving = [exams["B/cor"]]
    right, _ = ou.bar_score(ou.bar_table(fixed, moving))
    off = oc.rigid([0.0, 0.0, 0.0, 0.0, 1.5, 1.5], np.zeros(3))
    move, before, after = ou.refine(fixed, moving, off, reach=(0.01, 1.5))
    assert before < right - 0.05
    assert after > before + 0.05
    assert np.linalg.norm(move[:3, 3]) < 0.6


def test_scattered_residuals_become_a_local_scale():
    rng = np.random.default_rng(0)
    points = rng.uniform(0, 60, (40000, 3))
    wide = points[:, 0] > 30
    residual = rng.standard_normal(len(points)) * np.where(wide, 0.2, 0.05)
    scale = ox.scale_field(points, residual)
    probe = np.array([[10.0, 30.0, 30.0], [50.0, 30.0, 30.0], [500.0, 0.0, 0.0]])
    quiet, loud, nowhere = scale(probe)
    assert quiet == pytest.approx(0.05, rel=0.2)
    assert loud == pytest.approx(0.2, rel=0.2)
    assert quiet < nowhere < loud


def test_a_guest_exam_extends_the_lattice_and_is_doubted_only_where_home_measured(exams):
    home = ("A/sag", ["A/cor"])
    guests = {"B": ou.guest_order(exams, "A/sag", ["B/sag", "B/cor"])}
    assert guests["B"][0] == "B/cor"
    plain = ou.prepare(exams, home, guests, steps=5)
    wary = ou.prepare(exams, home, guests, steps=5, doubt=8.0)
    inner = ou.prepare(exams, home, guests, steps=5, extend=False)
    assert plain["notes"]["B"]["slope"] == pytest.approx(1.5, rel=0.05)
    # The guest reaches 10 mm further along the home reference's plane normal.
    grown = (plain["grid"].shape[2] - inner["grid"].shape[2]) * plain["grid"].spacing[2]
    assert 9.0 < grown < 18.0
    names = [b.name for b in plain["blocks"]]
    assert names == ["A/sag", "A/cor", "B/cor", "B/sag"]
    for a, b in zip(plain["blocks"][:2], wary["blocks"][:2], strict=True):
        np.testing.assert_allclose(a.sigma, b.sigma)
    reference = exams["A/sag"]
    for a, b in zip(plain["blocks"][2:], wary["blocks"][2:], strict=True):
        stack = plain["small"][a.name]
        world = a.index @ stack.affine[:3, :3].T + stack.affine[:3, 3]
        within = ou.inside(reference, world)
        assert within.any() and (~within).any()
        np.testing.assert_allclose(a.sigma[~within], b.sigma[~within])
        assert np.median(b.sigma[within]) > 3 * np.median(a.sigma[within])
    # On the home lattice the prior stays as it was. Beyond it the coronal guest leads.
    lead, down = plain["lead"], plain["down"]
    home = slice(down, down + inner["grid"].shape[2])
    assert (inner["lead"] == 2).all()
    assert (lead[:, :, home] == 2).all()
    rest = np.delete(lead, np.r_[home], axis=2)
    assert (rest == 0).mean() > 0.5
    np.testing.assert_array_equal(
        ou.reached(plain["small"]["B/cor"], plain["grid"]),
        ou.sampled(plain["small"]["B/cor"], plain["grid"])[1],
    )
    weights = ou.prior_weights(lead, 0.08, (0.1, 0.1, 1.0))
    np.testing.assert_allclose(weights[:, 0, 0, down], np.array([0.1, 0.1, 1.0]) / 0.08**2)
    stiff = np.argwhere(rest == 0)[0]
    stiff[2] += 0 if stiff[2] < down else inner["grid"].shape[2]
    np.testing.assert_allclose(weights[(slice(None), *stiff)], np.array([1.0, 0.1, 0.1]) / 0.08**2)
    # Each exam marks the nodes it touches. Only the guest touches the far side.
    seen = ou.support(plain["blocks"], plain["grid"], ["A", "B"])
    world = np.argwhere(seen == 2) @ plain["grid"].affine[:3, :3].T + plain["grid"].affine[:3, 3]
    assert len(world) > 1000
    assert world[:, 0].min() > 0
    assert (seen == 3).sum() > (seen == 1).sum()


def test_withheld_pixels_know_which_ones_another_exam_covers(exams):
    reference = exams["A/sag"]
    window = (np.array([0, 0]), np.array(reference.data.shape[:2]))
    count = reference.data.shape[2]
    covered = ou.covered(reference, list(range(count)), window, [exams["B/cor"]])
    # The second exam starts 10 mm to one side, so it misses the first planes on the other.
    side = reference.affine[0, 2] > 0
    near, far = (
        (covered[:, :, -1], covered[:, :, 0]) if side else (covered[:, :, 0], covered[:, :, -1])
    )
    assert near.mean() > 0.8
    assert far.mean() == 0


def test_withheld_guest_planes_start_from_their_neighbours(exams):
    stack = exams["B/cor"]
    data = stack.data.copy()
    data[:, :, [0, 3]] = np.nan
    filled = ou.filled_in(oc.Stack("cor", data, stack.affine, stack.thickness))
    np.testing.assert_allclose(filled.data[:, :, 0], stack.data[:, :, 1])
    np.testing.assert_allclose(
        filled.data[:, :, 3], 0.5 * (stack.data[:, :, 2] + stack.data[:, :, 4]), rtol=1e-6
    )
    made = ou.prepare(
        exams, ("A/sag", ["A/cor"]), {"B": ("B/cor", ["B/sag"])}, steps=5, hidden={"B/cor": [3]}
    )
    by_name = {b.name: b for b in made["blocks"]}
    assert 3 not in set(by_name["B/cor"].index[:, 2])
    assert np.isfinite(made["start"]).all()


def test_travel_measures_from_the_planes_of_the_stack_that_leads(exams):
    made = ou.prepare(exams, ("A/sag", ["A/cor"]), {"B": ("B/cor", ["B/sag"])}, steps=5)
    grid, home = made["grid"], made["home"]
    # A ramp along the plane normal of the home reference, one unit per millimetre.
    ramp = np.broadcast_to(np.arange(grid.shape[2], dtype="f") * grid.spacing[2], grid.shape)
    reference = made["small"]["A/sag"]
    np.testing.assert_allclose(oe.along(ramp, grid, reference), 1.0, rtol=1e-4)
    assert oe.along(ramp, grid, made["small"]["B/cor"]).max() < 1e-4
    carried = oe.travel(ramp, made, "A/sag")
    # Five lattice steps per plane spacing: zero on a plane, most between two planes.
    inside = carried[4, 4, home][5:-5]
    assert inside.min() == pytest.approx(0.0, abs=1e-3)
    assert inside.max() == pytest.approx(0.4 * reference.spacing[2], rel=0.05)
    # Where the coronal guest leads, a ramp along its planes carries no error.
    led = made["leader"] == made["leaders"].index("B/cor")
    assert led.any()
    assert carried[led].max() < 1e-3
