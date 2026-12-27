import numpy as np
import pytest
from prepare_phantoms import (
    PIXEL,
    SPHERE,
    Cone,
    Fork,
    Half,
    rasterise,
    surface_error,
    thick,
    tilted_cylinder,
)
from scipy import ndimage

from trasluz.core.volume import Volume, load_nifti, save_nifti
from trasluz.phantoms import Box, Cylinder, Sphere, chiral_block, make_grid, rotation_xyz
from trasluz.prepare import (
    InterpolationRecord,
    interpolate_files,
    interpolate_labels,
    needs_filling,
    slice_axis_of,
)

INTERVALS = (3.0, 4.4, 5.0)
PHASES = (0.0, 0.25, 0.5, 0.75)
SOLIDS = {
    "sphere": [SPHERE],
    "cylinder_20deg": [tilted_cylinder(20)],
    "cylinder_45deg": [tilted_cylinder(45)],
    "cone": [Cone((0, 0, 17), 34, 14)],
    "two_in_contact": [Half(SPHERE, (1, 0, 1)), Half(SPHERE, (-1, 0, -1))],
}


def both(volume, target=1.0):
    return [
        interpolate_labels(volume, target_spacing_mm=target, method=m).volume
        for m in ("nearest", "shape")
    ]


def mean_error(solids, interval, label=1):
    """Mean surface error of nearest and shape, averaged over four slice positions."""
    rows = []
    for phase in PHASES:
        volume = thick(solids, interval, phase=phase * interval)
        rows.append([surface_error(v, label, solids[label - 1])["mean"] for v in both(volume)])
    return np.mean(rows, axis=0)


# -- error against the analytic truth ----------------------------------------


@pytest.mark.parametrize("interval", INTERVALS)
@pytest.mark.parametrize(
    ("name", "largest_ratio"),
    # Measured ratios (Apple M1, 2026-12-26) lie 0.03 or more below these limits.
    [
        ("sphere", 0.70),
        ("cylinder_20deg", 0.88),
        ("cylinder_45deg", 0.64),
        ("cone", 0.82),
        ("two_in_contact", 0.70),
    ],
)
def test_mean_surface_error_is_lower_than_nearest(name, largest_ratio, interval):
    before, after = mean_error(SOLIDS[name], interval)
    assert after < largest_ratio * before


def test_error_is_below_a_tenth_of_the_interval_on_a_sphere():
    for interval in INTERVALS:
        assert mean_error([SPHERE], interval)[1] < 0.1 * interval


def test_two_structures_in_contact_leave_no_gap_and_no_overlap():
    volume = thick(SOLIDS["two_in_contact"], 4.4)
    out = interpolate_labels(volume, target_spacing_mm=1).volume
    whole = interpolate_labels(
        volume.with_data((volume.data > 0).astype(np.uint8)), target_spacing_mm=1
    ).volume
    lost = np.logical_xor(out.data > 0, whole.data > 0).sum() / (whole.data > 0).sum()
    assert lost < 0.01


# -- what it must never do ---------------------------------------------------


def random_labels(seed, shape=(24, 22, 6)):
    rng = np.random.default_rng(seed)
    noise = ndimage.gaussian_filter(rng.normal(size=(4, *shape)), (0, 2.5, 2.5, 0.6))
    data = noise.argmax(axis=0).astype(np.int16) * 7
    data[noise.max(axis=0) < 0.05] = 0
    return Volume(data, make_grid(shape, (0.8, 0.7, 4.0)))


@pytest.mark.parametrize("seed", range(5))
def test_no_label_appears_between_slices_that_both_lack_it(seed):
    volume = random_labels(seed)
    done = interpolate_labels(volume, target_spacing_mm=0.6)
    n, planes = done.record.subdivisions, done.record.measured_output_slices
    for k, plane in enumerate(planes[:-1]):
        allowed = {0, *np.unique(volume.data[:, :, k : k + 2])}
        assert set(np.unique(done.volume.data[:, :, plane + 1 : plane + n])) <= allowed


@pytest.mark.parametrize("method", ["shape", "nearest"])
def test_measured_slices_are_unchanged(method):
    volume = random_labels(3)
    done = interpolate_labels(volume, target_spacing_mm=0.6, method=method)
    kept = done.volume.data[:, :, done.record.measured_output_slices]
    assert np.array_equal(kept, volume.data)
    centres = done.volume.index_to_patient([[4, 5, k] for k in done.record.measured_output_slices])
    assert np.allclose(centres, volume.index_to_patient([[4, 5, k] for k in range(6)]))


def test_beyond_the_scan_the_last_outline_is_repeated():
    volume = random_labels(1)
    done = interpolate_labels(volume, target_spacing_mm=0.6)
    half = done.record.subdivisions // 2
    assert np.all(done.volume.data[:, :, :half] == volume.data[:, :, :1])
    assert np.all(done.volume.data[:, :, -half:] == volume.data[:, :, -1:])


# -- geometry ----------------------------------------------------------------


@pytest.mark.parametrize("reversed_axes", [(), (0,), (2,), (0, 1, 2)])
def test_oblique_grids_of_either_sign_keep_box_and_sign(reversed_axes):
    turned = {"direction": rotation_xyz(12, -25, 40), "reversed_axes": reversed_axes}
    volume = thick([SPHERE], 4.4, **turned)
    out = interpolate_labels(volume, target_spacing_mm=1).volume
    assert np.sign(out.determinant) == np.sign(volume.determinant)
    box = [np.array([-0.5] * 3), np.array(volume.shape) - 0.5]
    out_box = [np.array([-0.5] * 3), np.array(out.shape) - 0.5]
    assert np.allclose(volume.index_to_patient(box), out.index_to_patient(out_box))
    before, after = (surface_error(v, 1, SPHERE)["mean"] for v in both(volume))
    assert after < 0.7 * before


@pytest.mark.parametrize("axis", [0, 1, 2])
def test_the_slice_axis_comes_from_the_affine(axis):
    volume = random_labels(2)
    order = [0, 1]
    order.insert(axis, 2)
    turned = Volume(volume.data.transpose(order), volume.affine[:, [*order, 3]])
    assert slice_axis_of(turned) == axis
    a = interpolate_labels(volume, target_spacing_mm=0.6)
    b = interpolate_labels(turned, target_spacing_mm=0.6)
    assert b.record.slice_axis == axis
    assert np.array_equal(b.volume.data, a.volume.data.transpose(order))


@pytest.mark.parametrize(
    ("spacing", "expected"),
    [
        ((0.5, 0.5, 4.4), True),
        ((5, 0.8, 0.8), True),
        ((0.5, 0.5, 1.2), False),
        ((2, 2, 2.2), False),
    ],
)
def test_when_filling_is_wanted(spacing, expected):
    volume = Volume(np.zeros((4, 4, 4), dtype=np.uint8), make_grid((4, 4, 4), spacing))
    assert needs_filling(volume, 1.25) is expected


def test_reversing_the_slice_order_reverses_the_result():
    volume = random_labels(4)
    affine = volume.affine.copy()
    affine[:3, 3] = volume.index_to_patient([0, 0, volume.shape[2] - 1])
    affine[:3, 2] *= -1
    back = Volume(volume.data[:, :, ::-1], affine)
    a = interpolate_labels(volume, target_spacing_mm=0.6).volume
    b = interpolate_labels(back, target_spacing_mm=0.6).volume
    # Rounding may decide an exact tie differently, so a handful of voxels may differ.
    assert np.mean(a.data != b.data[:, :, ::-1]) < 1e-4


def test_the_chiral_phantom_stays_the_right_way_round():
    labels = chiral_block().labels
    truth = labels.data == 1
    affine = labels.affine.copy()
    affine[:3, 2] *= 4
    volume = Volume(labels.data[:, :, ::4], affine)
    out = interpolate_labels(volume, target_spacing_mm=labels.spacing[2]).volume
    centres = labels.index_to_patient(np.moveaxis(np.indices(labels.shape), 0, -1))
    index = np.rint(out.patient_to_index(centres)).astype(int)
    index = np.clip(index, 0, np.array(out.shape) - 1)
    back = out.data[tuple(np.moveaxis(index, -1, 0))] == 1

    for axis in range(3):
        # Only the voxels where the solid and its mirror image differ can tell them apart.
        telling = truth != np.flip(truth, axis)
        assert telling.sum() > 1000
        assert np.mean(back[telling] == truth[telling]) > 0.8


def test_same_input_gives_the_same_output():
    a, b = (interpolate_labels(random_labels(0), target_spacing_mm=0.6) for _ in range(2))
    assert np.array_equal(a.volume.data, b.volume.data) and a.record == b.record


def test_a_fine_grid_is_returned_as_it_is():
    volume = Volume(np.ones((5, 5, 5), dtype=np.uint8), make_grid((5, 5, 5), (1, 1, 1)))
    done = interpolate_labels(volume, target_spacing_mm=1)
    assert done.record.subdivisions == 1
    assert done.volume.same_grid(volume) and np.array_equal(done.volume.data, volume.data)


# -- the record --------------------------------------------------------------


def test_the_record_says_how_much_was_filled_in():
    # Slices at -22, -17.6, ..., 22 mm. A rod from -11 to 11 is seen on the five from -8.8 to 8.8.
    shape = (40, 40, 11)
    affine = make_grid(shape, (PIXEL, PIXEL, 4.4))
    rod = Box((0, 0, 0), (10, 10, 21.9))
    volume = Volume(rasterise([rod], shape, affine), affine)
    record = interpolate_labels(volume, target_spacing_mm=1).record
    assert (record.subdivisions, record.slice_interval_mm) == (5, pytest.approx(4.4))
    fill = record.structures[0]
    assert fill.measured_slices == 5 and not fill.cut_by_scan
    # Four gaps of four added slices of 0.88 mm, and two added slices past each end.
    assert fill.beyond_outer_outlines_mm == pytest.approx((1.76, 1.76))
    assert fill.filled_mm == pytest.approx((4 * 4 + 2 * 2) * 0.88)
    assert fill.extent_mm == pytest.approx(25 * 0.88)


def test_a_structure_cut_by_the_scan_is_marked():
    volume = random_labels(0)
    assert any(
        f.cut_by_scan for f in interpolate_labels(volume, target_spacing_mm=1).record.structures
    )


# -- documented failures, visible in the numbers -----------------------------


def test_failure_a_structure_between_two_slices_is_lost():
    # 13 slices centred on zero: one at 0 and one at 4.4 mm, with the sphere in between.
    volume = thick([Sphere((0, 0, 2.2), 1.8), Sphere((20, 0, 0), 8)], 4.4)
    assert volume.shape[2] == 13
    done = interpolate_labels(volume, target_spacing_mm=1)
    assert [f.label for f in done.record.structures] == [2]


def test_failure_a_flat_end_is_uncertain_by_half_an_interval():
    interval = 4.4
    errors = []
    for shift in np.arange(0, interval, 0.4):
        rod = Box((0, 0, shift), (12, 12, 20))
        out = interpolate_labels(thick([rod], interval), target_spacing_mm=1).volume
        ks = np.flatnonzero((out.data == 1).any(axis=(0, 1)))
        errors.append(out.index_to_patient([0, 0, ks[-1] + 0.5])[2] - (shift + 10))
    # Both signs occur, and the size comes close to half the interval but not past it.
    assert min(errors) < -0.3 * interval and max(errors) > 0.3 * interval
    assert np.abs(errors).max() <= interval / 2 + 1e-6


def test_failure_a_thin_oblique_rod_breaks_into_pieces():
    rod = tilted_cylinder(60)
    thin = type(rod)(centre=rod.centre, axis=rod.axis, radius=1.5, length=36)
    volume = thick([thin], 4.4)
    done = interpolate_labels(volume, target_spacing_mm=1)
    assert ndimage.label(done.volume.data, np.ones((3, 3, 3)))[1] > 1  # the truth is one piece
    assert done.record.structures[0].volume_change_pct < -10


def test_failure_a_narrow_rod_loses_volume():
    """Why volumes must come from the measured slices, not from the interpolated map."""
    rod = Cylinder((0, 0, 0), (1, 0, 0), 3, 40)
    volumes = []
    for phase in np.arange(16) / 16:
        maps = both(thick([rod], 4.4, phase=phase * 4.4))
        volumes.append([(v.data == 1).sum() * v.voxel_volume_mm3 for v in maps])
    nearest, shape = np.mean(volumes, axis=0) / rod.volume_mm3 - 1
    assert abs(nearest) < 0.03
    assert -0.20 < shape < -0.08


def test_a_fork_keeps_both_branches():
    fork = Fork()
    before, after = mean_error([fork], 4.4)
    assert after < 0.85 * before


# -- refusals and files ------------------------------------------------------


def test_refusals():
    good = random_labels(0)
    with pytest.raises(ValueError, match="integers"):
        interpolate_labels(good.with_data(good.data.astype(float)), target_spacing_mm=1)
    with pytest.raises(ValueError, match="unknown method"):
        interpolate_labels(good, target_spacing_mm=1, method="linear")
    with pytest.raises(ValueError, match="positive"):
        interpolate_labels(good, target_spacing_mm=0)
    cube = Volume(good.data, make_grid(good.shape, (2, 2, 2)))
    with pytest.raises(ValueError, match="no slice axis"):
        interpolate_labels(cube, target_spacing_mm=1)
    skewed = good.affine.copy()
    skewed[:3, 1] += 0.2 * skewed[:3, 0]
    with pytest.raises(ValueError, match="right angles"):
        interpolate_labels(Volume(good.data, skewed), target_spacing_mm=1)


def test_file_to_file(tmp_path):
    volume = random_labels(0)
    save_nifti(volume, tmp_path / "in.nii.gz")
    record = interpolate_files(tmp_path / "in.nii.gz", tmp_path / "out", target_spacing_mm=1)
    assert InterpolationRecord.load(tmp_path / "out" / "interpolation.json") == record
    direct = interpolate_labels(volume, target_spacing_mm=1).volume
    written = load_nifti(tmp_path / "out" / "labels.nii.gz")
    assert written.same_grid(direct) and np.array_equal(written.data, direct.data)
