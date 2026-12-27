"""Gate 2 on a box phantom whose sides are known by definition."""

import numpy as np
import pytest
from anatomy_phantom import GRIDS, TRUNK, build, mirrored, swap_labels

from trasluz.core.gates import Outcome
from trasluz.verify.orientation import check_orientation, mirrored_scan_was_checked


def run(volume, table):
    return {r.check: r for r in check_orientation(volume, table)}


def test_grids_cover_both_signs_of_the_determinant():
    signs = {np.sign(np.linalg.det(affine[:3, :3])) for affine, _ in GRIDS.values()}
    assert signs == {-1.0, 1.0}


HEART = [((5, 0, 80), (50, 40, 40)), ((40, -30, 50), (40, 40, 40))]  # base, then tip: front, lower, left
WITH_HEART = {k: v for k, v in TRUNK.items() if k not in ("liver", "spleen")} | {"heart": HEART}


@pytest.mark.parametrize("grid", GRIDS)
def test_correct_layout_passes(grid):
    r = run(*build(grid=grid))
    outcomes = {k: v.outcome for k, v in r.items()}
    assert outcomes.pop("heart_tip") == Outcome.NOT_RUN  # this phantom has no heart
    assert outcomes == dict.fromkeys(
        ("liver_spleen_size", "organ_sides", "paired_sides", "vessel_sides"), Outcome.PASS
    )
    assert not any(x.stops_pipeline for x in r.values())
    # Distances follow from the box centres: spleen +80, liver -60, kidneys +50 and -50.
    v = r["organ_sides"].values
    organ = dict(zip(v["evidence"], v["signed_distance_mm"], strict=True))
    assert organ["spleen_left_of_liver"] == pytest.approx(140, abs=3)
    assert organ["liver_right_of_spine"] == pytest.approx(60, abs=3)
    assert r["paired_sides"].values["left_minus_right_mm"] == [pytest.approx(100, abs=3)]
    assert r["vessel_sides"].values["aorta_minus_cava_mm"] == pytest.approx(28, abs=3)


@pytest.mark.parametrize("grid", GRIDS)
def test_mirrored_label_map_stops_the_pipeline(grid):
    """Labels and geometry disagree: a tool flipped the array after the model had run."""
    volume, table = build(grid=grid)
    r = run(mirrored(volume), table)
    assert r["organ_sides"].stops_pipeline
    assert r["paired_sides"].stops_pipeline
    assert r["vessel_sides"].outcome == Outcome.WARN


@pytest.mark.parametrize("grid", GRIDS)
def test_heart_shape_exposes_a_mirrored_scan_when_every_name_looks_right(grid):
    """The silent failure: the model names the pairs by side, so only the shape gives it away."""
    volume, table = build(WITH_HEART, grid=grid)
    good, bad = run(volume, table), run(swap_labels(mirrored(volume), table), table)
    assert good["heart_tip"].outcome == Outcome.PASS
    assert good["heart_tip"].values["tip_left_of_centre_mm"] > 10
    assert bad["paired_sides"].outcome == Outcome.PASS
    assert bad["heart_tip"].stops_pipeline
    assert mirrored_scan_was_checked(list(good.values()))


def test_heart_tip_is_found_without_using_the_side():
    volume, table = build({"heart": HEART})
    offset = run(volume, table)["heart_tip"].values["tip_left_of_centre_mm"]
    flipped = run(mirrored(volume), table)["heart_tip"].values["tip_left_of_centre_mm"]
    assert offset == pytest.approx(-flipped, abs=0.2)


def test_a_cut_heart_neither_confirms_nor_stops():
    volume, table = build({"heart": HEART})
    top = np.argwhere(volume.data)[:, 2].max()
    for v in (volume, mirrored(volume)):
        r = check_orientation(type(volume)(v.data[:, :, :top], volume.affine), table)
        assert r[0].outcome == Outcome.WARN
        assert not mirrored_scan_was_checked(r)


def test_liver_named_spleen_on_a_mirrored_scan():
    """As measured in the lab: the names sit on the right sides, with the sizes exchanged."""
    parts = TRUNK | {"liver": TRUNK["spleen"], "spleen": TRUNK["liver"]}
    volume, table = build(parts)
    r = run(mirrored(volume), table)
    assert r["organ_sides"].outcome == Outcome.PASS
    assert r["organ_sides"].values["detects_mirrored_scan"] is False
    assert "does not rule out a mirrored scan" in r["organ_sides"].message
    assert r["liver_spleen_size"].outcome == Outcome.WARN


def test_a_cut_heart_and_exchanged_sizes_together_stop_the_pipeline():
    parts = TRUNK | {"liver": TRUNK["spleen"], "spleen": TRUNK["liver"], "heart": HEART}
    volume, table = build(parts)
    top = np.argwhere(volume.data == table.by_key("heart").label)[:, 2].max()
    cut = type(volume)(mirrored(volume).data[:, :, :top], volume.affine)
    r = run(cut, table)
    assert r["heart_tip"].values["cut_by_the_scan"] is True
    assert r["heart_tip"].stops_pipeline


def test_mirrored_scan_without_organs_is_not_reported_as_checked():
    parts = {k: v for k, v in TRUNK.items() if k not in ("liver", "spleen")}
    volume, table = build(parts)
    r = run(swap_labels(mirrored(volume), table), table)
    assert r["heart_tip"].outcome == r["organ_sides"].outcome == Outcome.NOT_RUN
    assert r["paired_sides"].outcome == Outcome.PASS
    assert "does not rule out a mirrored scan" in r["paired_sides"].message
    assert not mirrored_scan_was_checked(list(r.values()))


def test_one_swapped_pair_stops_the_pipeline():
    volume, table = build()
    r = run(swap_labels(volume, table, {"kidney_left"}), table)
    assert r["paired_sides"].stops_pipeline
    assert r["paired_sides"].values["swapped"] == ["kidney"]
    assert r["organ_sides"].outcome == Outcome.PASS


def test_no_evidence_is_not_run():
    volume, table = build({k: v for k, v in TRUNK.items() if k.startswith("vertebrae")})
    assert {r.outcome for r in check_orientation(volume, table)} == {Outcome.NOT_RUN}


def test_a_specks_side_does_not_stop_a_study():
    parts = TRUNK | {"femur_left": ((-90, 0, -80), (6, 6, 6)), "femur_right": ((90, 0, -80), (6, 6, 6))}
    r = run(*build(parts))["paired_sides"]
    assert r.outcome == Outcome.WARN
    assert r.values["swapped"] == ["femur"]


def test_an_organ_cut_at_the_side_warns_instead_of_stopping():
    """Only the part of a liver left of the spine is in the field of view."""
    parts = {"liver": ((110, -10, 0), (170, 60, 60)), "vertebrae": ((0, 50, 0), (36, 24, 180))}
    r = run(*build(parts))["organ_sides"]
    assert r.outcome == Outcome.WARN
    assert r.values["cut_by_the_scan"] == ["liver_right_of_spine"]


def test_patient_away_from_the_scanner_centre():
    """x = 0 is a scanner position, not the middle of the patient."""
    volume, table = build()
    affine = volume.affine.copy()
    affine[0, 3] += 300
    moved = type(volume)(volume.data, affine)
    assert run(moved, table)["organ_sides"].outcome == Outcome.PASS
    assert run(mirrored(moved), table)["organ_sides"].stops_pipeline
