"""Outlines moved to the edges of the image. The truth is a formula: an ellipse in every slice."""

import numpy as np
import pytest

from trasluz.core.structures import Structure, StructureTable
from trasluz.core.volume import Volume
from trasluz.prepare import can_refine, interpolate_labels, left_as_drawn, refine_labels
from trasluz.prepare.interpolate import to_the_border
from trasluz.prepare.refine import RefineParameters
from trasluz.verify.image_edges import outline_points

PIXEL, INTERVAL, MODEL = 0.5, 4.0, 1.5
CENTRE = np.array([20.3, 19.6])
RADII = np.array([12.0, 9.0])
AFFINE = np.diag([PIXEL, PIXEL, INTERVAL, 1.0])


def level(x, y):
    """Below 1 inside the ellipse."""
    return np.hypot((x - CENTRE[0]) / RADII[0], (y - CENTRE[1]) / RADII[1])


def picture(noise=0.0, seed=0, inner=100.0, outer=0.0) -> Volume:
    n = 80
    fine = (np.arange(n * 4) + 0.5) / 4 * PIXEL - PIXEL / 2
    x, y = np.meshgrid(fine, fine, indexing="ij")
    share = (level(x, y) <= 1).reshape(n, 4, n, 4).mean((1, 3))
    data = outer + (inner - outer) * np.repeat(share[:, :, None], 6, axis=2)
    data = data + np.random.default_rng(seed).normal(0, noise, data.shape)
    return Volume(data.astype(np.float32), AFFINE)


def from_model() -> Volume:
    """The ellipse on the model's grid, copied to the pixels: steps of 1.5 mm."""
    n = np.arange(80) * PIXEL
    x, y = np.meshgrid(*[np.rint(n / MODEL) * MODEL] * 2, indexing="ij")
    return Volume(np.repeat((level(x, y) <= 1)[:, :, None], 6, 2).astype(np.uint8), AFFINE)


def error(labels, outline=None, step_mm=0.0):
    """Distance of the outline to the ellipse, to first order, in mm."""
    points, _ = outline_points(labels, 1, outline, step_mm)
    x, y = points[:, 0], points[:, 1]
    f = level(x, y)
    slope = np.hypot((x - CENTRE[0]) / RADII[0] ** 2, (y - CENTRE[1]) / RADII[1] ** 2) / f
    return np.abs(f - 1) / slope


@pytest.mark.parametrize("contrast", [(100.0, 0.0), (0.0, 100.0)])
@pytest.mark.parametrize("noise", [0.0, 10.0])
def test_the_outline_comes_to_lie_on_the_edge_of_the_image(contrast, noise):
    image, start = picture(noise, inner=contrast[0], outer=contrast[1]), from_model()
    done = refine_labels(image, start, MODEL)
    after = error(done.labels, done.outline)
    before = error(start, step_mm=MODEL)
    assert after.mean() < 0.5 * before.mean()
    assert after.mean() < 0.25 * PIXEL
    assert np.percentile(after, 95) < min(PIXEL, 0.75 * np.percentile(before, 95))
    (row,) = done.record.structures
    assert row.changed and row.on_edge_share > 0.95
    assert row.moved_p95_mm <= done.record.reach_mm


def test_where_the_image_shows_nothing_the_outline_of_the_model_stays():
    flat = picture().with_data(np.full((80, 80, 6), 7.0, np.float32))
    done = refine_labels(flat, from_model(), MODEL)
    (row,) = done.record.structures
    assert row.moved_p95_mm < 1e-3
    assert row.on_edge_share == 0
    # Only the steps are gone.
    assert abs(row.volume_change_pct) < 1


def test_an_edge_farther_away_than_the_reach_is_not_followed():
    image, start = picture(), from_model()
    far = image.with_data(np.roll(image.data, 12, axis=0))  # 6 mm
    done = refine_labels(far, start, MODEL)
    points, _ = outline_points(done.labels, 1, done.outline)
    first, _ = outline_points(start, 1, step_mm=MODEL)
    gap = np.linalg.norm(points[:, None, :] - first[None], axis=2).min(1)
    assert gap.max() <= done.record.reach_mm + PIXEL


def test_neighbours_keep_a_common_outline_and_do_not_overlap():
    start = from_model()
    two = start.with_data(np.where((np.arange(80) > 40)[:, None, None], 2, 1) * start.data)
    done = refine_labels(picture(), two, MODEL)
    whole = refine_labels(picture(), start, MODEL)
    assert set(np.unique(done.labels.data)) == {0, 1, 2}
    # No gap opens along the seam: together they fill what one structure fills.
    inner = np.s_[36:46, 30:50, :]
    assert np.all(done.labels.data[inner] > 0)
    assert np.mean((done.labels.data > 0) != (whole.labels.data > 0)) < 0.002


def test_where_two_structures_claim_a_strip_the_distance_is_to_their_border():
    best, second = np.array([3.0, 1.0, 0.5, -0.4, 2.0]), np.array([1.0, 1.0, -0.2, -0.4, -9.0])
    assert to_the_border(best, second) == pytest.approx([1.0, 1e-3, 0.35, 0.4, 2.0])


def test_next_to_a_shared_border_no_distance_is_larger_than_a_pixel():
    """Noise pulls the outlines of two neighbours apart and over one another."""
    start = from_model()
    side = np.where((np.arange(80) > 40)[:, None, None], 2, 1)
    done = refine_labels(picture(60.0), start.with_data(side * start.data), MODEL)
    labels, away = done.labels.data, done.outline.data
    touching = (labels[1:] != labels[:-1]) & (labels[1:] > 0) & (labels[:-1] > 0)
    assert touching.sum() > 100
    assert max(away[1:][touching].max(), away[:-1][touching].max()) <= PIXEL

    full = interpolate_labels(done.labels, target_spacing_mm=1.0, outline=done.outline)
    kept = np.array(full.record.measured_output_slices)
    assert np.array_equal(full.volume.data[:, :, kept], labels)


def test_a_structure_too_small_to_solve_keeps_the_voxels_of_the_model():
    start = from_model()
    start.data[2:4, 70, 1] = 5
    done = refine_labels(picture(), start, MODEL)
    assert np.array_equal(done.labels.data == 5, start.data == 5)


def test_an_outline_that_is_kept_does_not_follow_the_image():
    start = from_model()
    moved = refine_labels(picture(), start, MODEL)
    kept = refine_labels(picture(), start, MODEL, keep={1})
    (row,) = kept.record.structures
    assert (row.changed, row.moved_p95_mm, row.on_edge_share) == (False, 0.0, None)
    blank = picture().with_data(np.zeros(start.shape, np.float32))
    assert np.array_equal(kept.labels.data, refine_labels(blank, start, MODEL, keep={1}).labels.data)
    assert error(kept.labels, kept.outline).mean() > 1.5 * error(moved.labels, moved.outline).mean()


def test_of_the_spine_model_only_the_bones_are_moved():
    def row(label, key, model):
        names = {n: key for n in ("clinical_name", "name_en", "name_es")}
        return Structure(label=label, key=key, model=model, **names)

    fine, general = "TotalSpineSeg 1", "TotalSegmentator 1 total_mr"
    keys = ["vertebrae_L1", "sacrum", "intervertebral_disc_L1_L2", "spinal_canal", "spinal_cord"]
    rows = [row(n, key, fine) for n, key in enumerate(keys, 1)]
    rows.append(row(9, "intervertebral_discs", general))
    assert left_as_drawn(StructureTable(structures=rows)) == {3, 4, 5}


def test_back_muscles_and_iliopsoas_stay_as_drawn_on_mr_only():
    def rows(model):
        keys = ("autochthon_left", "iliopsoas_right", "gluteus_maximus_left", "liver")
        return StructureTable(structures=[
            Structure(label=n, key=k, model=model, clinical_name=k, name_en=k, name_es=k) for n, k in enumerate(keys, 1)
        ])

    assert left_as_drawn(rows("TotalSegmentator 1 total_mr")) == {1, 2}
    assert left_as_drawn(rows("TotalSegmentator 1 total")) == set()


def test_the_result_repeats():
    a, b = (refine_labels(picture(5.0), from_model(), MODEL) for _ in range(2))
    assert np.array_equal(a.labels.data, b.labels.data)
    assert np.array_equal(a.outline.data, b.outline.data)


def test_images_no_finer_than_the_model_are_left_alone():
    coarse = Volume(np.zeros((9, 9, 9), np.float32), np.diag([1.5, 1.5, 1.5, 1]))
    assert not can_refine(coarse, MODEL)
    assert not can_refine(picture(), None)
    with pytest.raises(ValueError, match="not finer"):
        refine_labels(coarse, coarse.with_data(np.zeros((9, 9, 9), np.uint8)), MODEL)


def test_the_refined_outline_survives_the_filling_of_the_gaps():
    done = refine_labels(picture(), from_model(), MODEL)
    full = interpolate_labels(done.labels, target_spacing_mm=1.0, outline=done.outline)
    kept = np.array(full.record.measured_output_slices)
    assert np.array_equal(full.volume.data[:, :, kept], done.labels.data)
    # The ellipse is the same in every slice, so it must be so between them.
    assert error(full.volume, full.outline).mean() < 0.25 * PIXEL


def test_parameters_are_in_the_record():
    done = refine_labels(picture(), from_model(), MODEL, RefineParameters(gain=3.0))
    assert done.record.parameters["gain"] == 3.0
    assert done.record.model_resolution_mm == MODEL
