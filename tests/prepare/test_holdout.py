"""The choice of the reach by hiding measured slices. Expected values come from the phantoms."""

import json

import numpy as np
import pytest
from prepare_phantoms import PIXEL, SPHERE, Cone, Half, surface_error, thick, tilted_cylinder

from trasluz.core.gates import Outcome
from trasluz.core.volume import Volume, load_nifti, save_nifti
from trasluz.phantoms import Cylinder, make_grid
from trasluz.prepare import (
    InterpolationRecord,
    check_measured_slices,
    interpolate,
    interpolate_files,
    interpolate_labels,
)
from trasluz.prepare.holdout import MARGIN, MIN_OUTLINES, REACHES, USUAL_REACH, outline_length_mm

INTERVAL = 4.0


def sliding_box(step_mm: float, slices: int = 9) -> Volume:
    """A block 60 mm wide that moves sideways by ``step_mm`` from slice to slice.

    It runs through the whole height of the image, 60 mm. The edge of an image is not an outline,
    so only the two sides that move count.
    """
    shape = (320, 120, slices)
    data = np.zeros(shape, dtype=np.uint8)
    for k in range(slices):
        start = 20 + round(k * step_mm / PIXEL)
        data[start : start + 120, :, k] = 1
    return Volume(data, make_grid(shape, (PIXEL, PIXEL, INTERVAL)))


def chosen(volume):
    return interpolate_labels(volume, target_spacing_mm=1.0)


def usual(volume):
    return interpolate_labels(volume, target_spacing_mm=1.0, choose_reach=False)


@pytest.mark.parametrize(("step", "reach"), [(3.0, 0.5), (6.0, 0.75), (8.0, 1.0)])
def test_the_error_on_a_sliding_block_is_what_the_geometry_says(step, reach):
    """Between two slices 2 * INTERVAL apart, a distance counts up to L = reach * 2 * INTERVAL.

    Along the two edges that slide, both neighbours are at their limit wherever the edge moved
    further than L, so nothing is predicted there: the outline is off by ``step`` - L.
    """
    fill = chosen(sliding_box(step)).record.structures[0]
    assert fill.reach_intervals == reach
    # The length counts all four sides of the mask and is corrected for the steps of the pixels.
    sides, perimeter = 2 * 60, (2 * 60 + 2 * 60) * np.pi / 4
    for r in REACHES:
        expected = max(step - r * 2 * INTERVAL, 0) * sides / perimeter
        # One pixel along the sliding edges: where a voxel centre lies on the limit.
        assert fill.hold_out.error_mm[f"{r:g}"] == pytest.approx(
            expected, abs=PIXEL * sides / perimeter
        )
    assert fill.hold_out.hidden_slices == 7


def test_the_length_of_an_outline():
    y, x = np.mgrid[-60:60, -60:60] * PIXEL
    assert outline_length_mm(x**2 + y**2 < 20**2, (PIXEL, PIXEL)) == pytest.approx(
        2 * np.pi * 20, rel=0.02
    )


@pytest.mark.parametrize("phase", [0.0, 0.25, 0.5, 0.75])
@pytest.mark.parametrize("degrees", [55, 60])
def test_a_steep_cylinder_gets_a_longer_reach_and_comes_closer_to_its_formula(degrees, phase):
    a = np.radians(degrees)
    rod = Cylinder((0.3, -0.2, 0.4), (np.sin(a), 0, np.cos(a)), radius=11, length=36)
    volume = thick([rod], 4.4, phase=phase * 4.4)
    old, new = usual(volume), chosen(volume)
    assert new.record.structures[0].reach_intervals > USUAL_REACH
    before, after = (surface_error(d.volume, 1, rod)["mean"] for d in (old, new))
    assert after < before


@pytest.mark.parametrize("solid", [SPHERE, Cone((0, 0, 17), 34, 14), tilted_cylinder(0)])
def test_the_choice_does_not_harm_a_solid_with_known_shape(solid):
    for phase in (0.0, 0.5):
        volume = thick([solid], 4.4, phase=phase * 4.4)
        old, new = usual(volume), chosen(volume)
        before, after = (surface_error(d.volume, 1, solid)["mean"] for d in (old, new))
        assert after < before + 0.02  # mm


def test_a_straight_column_keeps_the_usual_reach_and_the_same_result():
    volume = sliding_box(0.0)
    done = chosen(volume)
    fill = done.record.structures[0]
    assert (fill.reach_intervals, fill.hold_out.result) == (USUAL_REACH, "usual_reach_kept")
    assert set(fill.hold_out.error_mm.values()) == {0.0}
    assert np.array_equal(done.volume.data, usual(volume).volume.data)


@pytest.mark.parametrize("slices", [1, 2, MIN_OUTLINES - 1, MIN_OUTLINES])
def test_with_too_few_outlines_nothing_changes(slices):
    volume = sliding_box(6.0, slices)
    done = chosen(volume)
    fill = done.record.structures[0]
    if slices < MIN_OUTLINES:
        assert fill.hold_out.result == "too_few_slices" and fill.hold_out.error_mm == {}
        assert fill.reach_intervals == USUAL_REACH
        assert np.array_equal(done.volume.data, usual(volume).volume.data)
    else:
        assert fill.hold_out.result == "other_reach_predicts_better"


def test_a_gain_within_the_margin_is_not_taken():
    for step in np.arange(0, 10, 0.5):
        fill = chosen(sliding_box(step)).record.structures[0]
        errors = fill.hold_out.error_mm
        best = min(errors.values())
        assert (fill.reach_intervals != USUAL_REACH) == (best < (1 - MARGIN) * errors["0.5"])


def test_every_structure_is_judged_on_its_own():
    straight, sliding = sliding_box(0.0), sliding_box(6.0)
    data = np.concatenate([straight.data[:160], 2 * sliding.data], axis=0)
    both = Volume(data, straight.affine)
    reach = {f.label: f.reach_intervals for f in chosen(both).record.structures}
    assert reach == {1: USUAL_REACH, 2: 0.75}


def test_the_measured_slices_stay_and_the_result_repeats():
    volume = thick([tilted_cylinder(60)], 4.4)
    a, b = chosen(volume), chosen(volume)
    gate = check_measured_slices(volume, a)
    assert gate.outcome is Outcome.PASS
    assert gate.values["structures_tested_by_hiding_slices"] == 1
    assert gate.values["structures_with_a_longer_reach"] == (
        a.record.structures[0].reach_intervals > USUAL_REACH
    )
    assert np.array_equal(a.volume.data, b.volume.data) and a.record == b.record


def filled_with(volume, limits, usual=2.2, n=5):
    out = np.repeat(volume.data, n, axis=2)
    interpolate._fill(volume.data, out, n, (PIXEL, PIXEL), limits, usual)
    return out


def test_two_reaches_open_no_gap_between_structures_in_contact():
    volume = thick([Half(SPHERE, (1, 0, 1)), Half(SPHERE, (-1, 0, -1))], 4.4)
    even, uneven = (filled_with(volume, {1: 2.2, 2: limit}) for limit in (2.2, 4.4))
    seams = 0
    for k in range(volume.shape[2] - 1):
        a, b = volume.data[:, :, k], volume.data[:, :, k + 1]
        seam = (a > 0) & (b > 0) & (a != b)
        between = slice(k * 5 + 3, k * 5 + 7)
        assert (uneven[:, :, between][seam] > 0).sum() >= (even[:, :, between][seam] > 0).sum()
        seams += seam.sum()
    assert seams > 1000


def test_a_real_gap_between_two_structures_stays_open():
    """Two blocks 4 mm apart, the second with a longer reach. Both move by 1 mm per slice."""
    data = np.zeros((120, 40, 7), dtype=np.uint8)
    for k in range(7):
        data[10 + 2 * k : 40 + 2 * k, :, k] = 1
        data[48 + 2 * k : 90 + 2 * k, :, k] = 2
    volume = Volume(data, make_grid(data.shape, (PIXEL, PIXEL, 4.4)))
    out = filled_with(volume, {1: 2.2, 2: 4.4})
    empty = (out[10:102] == 0).sum(axis=0) * PIXEL
    # The gap itself, plus what lies beside the blocks in the part of the image looked at.
    beside = 92 * PIXEL - (30 + 42) * PIXEL
    assert np.abs(empty - beside).max() <= 2 * PIXEL


def test_the_record_says_what_was_tested(tmp_path):
    save_nifti(sliding_box(6.0), tmp_path / "in.nii.gz")
    record = interpolate_files(tmp_path / "in.nii.gz", tmp_path / "out", target_spacing_mm=1)
    again = InterpolationRecord.load(tmp_path / "out" / "interpolation.json")
    assert again == record and set(again.structures[0].hold_out.error_mm) == {"0.5", "0.75", "1"}
    assert load_nifti(tmp_path / "out" / "labels.nii.gz").shape[2] == 9 * record.subdivisions


def test_a_record_from_before_the_choice_still_loads(tmp_path):
    record = interpolate_labels(sliding_box(0.0), target_spacing_mm=1).record
    old = json.loads(record.model_dump_json())
    old["schema_version"] = "0.1"
    for row in old["structures"]:
        del row["reach_intervals"], row["hold_out"]
    (tmp_path / "old.json").write_text(json.dumps(old))
    assert InterpolationRecord.load(tmp_path / "old.json").structures[0].reach_intervals is None


def test_the_choice_can_be_switched_off():
    fill = usual(sliding_box(6.0)).record.structures[0]
    assert (fill.reach_intervals, fill.hold_out) == (USUAL_REACH, None)


def test_a_choice_can_be_repeated_without_the_test():
    volume = sliding_box(6.0)
    first = chosen(volume)
    reach = {s.label: s.reach_intervals for s in first.record.structures}
    again = interpolate_labels(volume, target_spacing_mm=1.0, reaches=reach)
    assert np.array_equal(again.volume.data, first.volume.data)
    assert again.record.structures[0].hold_out is None
    with pytest.raises(ValueError, match="a reach is one of"):
        interpolate_labels(volume, target_spacing_mm=1.0, reaches={1: 3.0})


def test_a_longer_reach_that_a_later_check_refused_gives_way_to_the_usual_one():
    a = np.radians(55)
    rod = Cylinder((0.3, -0.2, 0.4), (np.sin(a), 0, np.cos(a)), radius=11, length=36)
    volume = thick([rod], 4.4)
    assert chosen(volume).record.structures[0].hold_out.result == "other_reach_predicts_better"
    held = interpolate_labels(volume, target_spacing_mm=1.0, usual_reach_for=[1])
    fill = held.record.structures[0]
    assert fill.reach_intervals == USUAL_REACH
    assert fill.hold_out.result == "other_reach_not_accepted"
    assert fill.hold_out.error_mm  # the test and its figures stay on record
    assert np.array_equal(held.volume.data, usual(volume).volume.data)
    # A label the test did not move is not marked.
    column = thick([Cylinder((0, 0, 0), (0, 0, 1), radius=11, length=36)], 4.4)
    kept = interpolate_labels(column, target_spacing_mm=1.0, usual_reach_for=[1])
    assert kept.record.structures[0].hold_out.result == "usual_reach_kept"
