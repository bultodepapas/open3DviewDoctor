"""Each gate 1 tolerance, just inside and just outside; and inputs that claim or hold too much.

The limits are those written in ``ingest/tolerances.py``. They are repeated here as numbers
on purpose: a test that read them from the module would follow any change.
"""

import gzip
import time
import zlib

import nibabel as nib
import numpy as np
import pytest
import synthetic_dicom as sd
from pydicom.uid import DeflatedExplicitVRLittleEndian

from trasluz.core.gates import Outcome
from trasluz.core.volume import Volume, load_nifti
from trasluz.ingest import LimitExceeded, Limits, discover, ingest_study
from trasluz.ingest.second_reader import cross_check


def stacks(tmp_path, **kw):
    study = ingest_study(tmp_path / "in", tmp_path / "out", **kw)
    return [stack for _, stack in study.stacks()]


def gate(stack, check):
    return next((g for g in stack.gates if g.check == check), None)


def judged(tmp_path, slices, check, tags=None):
    """The outcome of one check on a classic series that must form a single stack."""
    sd.write_classic(slices, tmp_path / "in", tags)
    (stack,) = stacks(tmp_path)
    return gate(stack, check).outcome


def expected(ok, kind=Outcome.FAIL):
    return Outcome.PASS if ok else kind


# -- limits of position ------------------------------------------------------------


@pytest.mark.parametrize(
    ("step", "moved", "ok"),
    [
        # 0.2 mm, where a tenth of the spacing would allow 0.3 mm.
        (3.0, 0.19, True),
        (3.0, 0.21, False),
        # A tenth of the spacing.
        (1.5, 0.14, True),
        (1.5, 0.16, False),
        # Never below 0.1 mm, the most that rounding to one decimal can move a slice.
        (0.6, 0.09, True),
        (0.6, 0.11, False),
    ],
)
def test_one_slice_off_the_even_grid(tmp_path, step, moved, ok):
    slices = sd.regular(step=step, thickness=step)
    slices.positions[5] = slices.positions[5] + np.array([0, 0, moved])
    assert judged(tmp_path, slices, "slice_spacing_uniform") is expected(ok)


@pytest.mark.parametrize(("shift", "ok"), [(0.19, True), (0.21, False)])
def test_sideways_shift_over_the_whole_stack(tmp_path, shift, ok):
    slices = sd.regular(n=12, shear=(0.0, shift / 11))  # 12 slices have 11 steps
    assert judged(tmp_path, slices, "slice_step_along_normal") is expected(ok)


@pytest.mark.parametrize(("ratio", "ok"), [(1.49, True), (1.51, False)])
def test_an_interval_that_means_a_missing_slice(tmp_path, ratio, ok):
    slices = sd.regular(step=2.0)
    extra = np.array([0, 0, 2.0 * (ratio - 1)])
    slices.positions = [p + extra * (k >= 6) for k, p in enumerate(slices.positions)]
    assert judged(tmp_path, slices, "no_missing_slices") is expected(ok)


@pytest.mark.parametrize(("apart", "ok"), [(0.06, True), (0.04, False)])
def test_two_slices_at_one_position(tmp_path, apart, ok):
    slices = sd.regular()
    slices.positions[6] = slices.positions[5] + np.array([0, 0, apart])
    assert judged(tmp_path, slices, "slice_positions_unique") is expected(ok)


# -- limits within the slice ----------------------------------------------------------


@pytest.mark.parametrize(("angle", "n_stacks"), [(0.045, 1), (0.055, 2)])
def test_a_slice_turned_by_more_than_the_limit_leaves_the_stack(tmp_path, angle, n_stacks):
    datasets = sd.classic_datasets(sd.regular(), sd.Tags())
    row, col = sd.turned(angle)
    for ds in datasets[6:]:
        ds.ImageOrientationPatient = [f"{v:.10f}" for v in (*row, *col)]
    sd.write_all(datasets, tmp_path / "in")
    assert len(stacks(tmp_path)) == n_stacks


@pytest.mark.parametrize(("lean", "ok"), [(0.0009, True), (0.0011, False)])
def test_axes_must_be_perpendicular(tmp_path, lean, ok):
    slices = sd.regular(((1.0, 0.0, 0.0), (lean, 1.0, 0.0)))
    assert judged(tmp_path, slices, "in_plane_axes_orthonormal") is expected(ok)


@pytest.mark.parametrize(("drift", "ok"), [(0.19, True), (0.21, False)])
def test_pixel_spacing_that_changes_between_slices(tmp_path, drift, ok):
    datasets = sd.classic_datasets(sd.regular(rows=20, cols=24), sd.Tags())
    datasets[4].PixelSpacing = [0.8, round(0.5 + drift / 24, 6)]  # over the longer side
    sd.write_all(datasets, tmp_path / "in")
    (stack,) = stacks(tmp_path)
    assert gate(stack, "pixel_spacing_uniform").outcome is expected(ok)


# -- limits of depth ---------------------------------------------------------------------


@pytest.mark.parametrize(("n", "ok"), [(3, True), (2, False)])
def test_fewest_slices(tmp_path, n, ok):
    assert judged(tmp_path, sd.regular(n=n), "enough_slices") is expected(ok)


@pytest.mark.parametrize(("n", "slab"), [(9, True), (10, False)])
def test_a_thin_slab_is_named(tmp_path, n, slab):
    sd.write_classic(sd.regular(n=n), tmp_path / "in")
    (stack,) = stacks(tmp_path)
    assert (gate(stack, "slab_depth") is not None) is slab


@pytest.mark.parametrize(
    ("step", "thickness", "ok"),
    [(1.04, 1.0, True), (1.06, 1.0, False), (1.0, 1.25, True), (1.0, 1.26, False)],
)
def test_gaps_and_overlap(tmp_path, step, thickness, ok):
    slices = sd.regular(step=step, thickness=thickness)
    assert judged(tmp_path, slices, "slices_contiguous") is expected(ok, Outcome.WARN)


# -- the second reader ----------------------------------------------------------------------


def _read_by_us(tmp_path, extra=None):
    from trasluz.ingest.frames import read_image
    from trasluz.ingest.pixels import load_volume
    from trasluz.ingest.stacks import group_series

    sd.write_classic(sd.regular(), tmp_path / "in", sd.ct(**(extra or {})))
    found = discover(tmp_path / "in", tmp_path / "w")
    (series,) = group_series([read_image(f) for f in found.files])
    (stack,) = series.stacks
    return stack, load_volume(stack)[0]


@pytest.mark.parametrize(("shift", "ok"), [(0.19, True), (0.21, False)])
def test_the_second_reader_places_the_corners(tmp_path, shift, ok):
    stack, volume = _read_by_us(tmp_path)
    affine = volume.affine.copy()
    affine[2, 3] += shift
    geometry, _ = cross_check(stack, Volume(volume.data, affine), series_was_split=False)
    assert geometry.outcome is expected(ok)


def test_one_huge_value_does_not_excuse_an_error_elsewhere(tmp_path):
    # The marker voxel of 3000 becomes 3e9, all others stay below 9e8.
    stack, volume = _read_by_us(tmp_path, {"RescaleSlope": 1_000_000, "RescaleIntercept": 0})
    _, pixels = cross_check(stack, volume, series_was_split=False)
    assert pixels.outcome is Outcome.PASS
    data = volume.data.copy()
    place = np.unravel_index(np.argmin(np.abs(data - 1e6)), data.shape)
    data[place] += 1000  # a thousandth of this voxel, a three-millionth of the largest
    _, pixels = cross_check(stack, volume.with_data(data), series_was_split=False)
    assert pixels.outcome is Outcome.FAIL


# -- values that are no numbers ----------------------------------------------------------------


def test_values_that_overflow_stop_the_stack(tmp_path):
    sd.write_classic(sd.regular(), tmp_path / "in", sd.ct(RescaleSlope="1e300"))
    (stack,) = stacks(tmp_path)
    assert not stack.usable and stack.volume_file is None
    assert gate(stack, "values_finite").stops_pipeline


def test_a_huge_offset_does_not_wrap_around(tmp_path):
    sd.write_classic(sd.regular(), tmp_path / "in", sd.ct(RescaleIntercept=2_147_483_000))
    (stack,) = stacks(tmp_path)
    assert not stack.usable
    assert gate(stack, "pixels_decoded").stops_pipeline


# -- files that claim or hold too much --------------------------------------------------------------


def _multiframe(tmp_path, claimed=None):
    path = tmp_path / "in" / "a"
    sd.write_enhanced([sd.regular()], path)
    if claimed is not None:
        import pydicom

        ds = pydicom.dcmread(path)
        ds.NumberOfFrames = claimed
        ds.save_as(path)


@pytest.mark.parametrize("claimed", [11, 13, 0, -1, 20_000, 2_000_000_000])
def test_a_frame_count_that_does_not_fit_the_file_is_left_out(tmp_path, claimed):
    from trasluz.ingest import IngestError

    _multiframe(tmp_path, claimed)
    start = time.perf_counter()
    with pytest.raises(IngestError):
        ingest_study(tmp_path / "in", tmp_path / "out")
    assert time.perf_counter() - start < 5  # refused from the header, not after building frames


def test_the_number_of_frames_is_limited(tmp_path):
    from trasluz.ingest.frames import FRAME_COUNT, read_image

    _multiframe(tmp_path)
    (file,) = discover(tmp_path / "in", tmp_path / "w").files
    assert not isinstance(read_image(file, Limits(max_frames=12)), str)
    assert read_image(file, Limits(max_frames=11)) == FRAME_COUNT


SMALL = Limits(ratio_exempt_bytes=1_000_000)


def test_a_packed_nifti_that_expands_too_much_is_refused(tmp_path):
    (tmp_path / "in").mkdir()
    image = nib.Nifti1Image(np.zeros((200, 200, 200), np.int16), np.eye(4))
    image.header.set_xyzt_units("mm")
    nib.save(image, tmp_path / "in" / "a.nii.gz")
    assert len(gzip.decompress((tmp_path / "in" / "a.nii.gz").read_bytes())) > 16_000_000
    with pytest.raises(LimitExceeded):
        stacks(tmp_path, limits=SMALL)


def _deflated(tmp_path, pixels):
    slices = sd.regular(n=1, rows=pixels.shape[0], cols=pixels.shape[1])
    slices.pixels = pixels[np.newaxis]
    (ds,) = sd.classic_datasets(slices, sd.Tags())
    ds.file_meta.TransferSyntaxUID = DeflatedExplicitVRLittleEndian
    sd.write_all([ds], tmp_path / "in")


def test_a_deflated_dicom_file_that_expands_too_much_is_refused(tmp_path, monkeypatch):
    _deflated(tmp_path, np.zeros((2000, 2000), np.int16))
    produced = []
    real = zlib.decompressobj

    class Counting:
        def __init__(self, *a):
            self.inner = real(*a)

        def decompress(self, *a):
            produced.append(len(out := self.inner.decompress(*a)))
            return out

        def __getattr__(self, name):
            return getattr(self.inner, name)

    monkeypatch.setattr(zlib, "decompressobj", Counting)
    with pytest.raises(LimitExceeded):
        discover(tmp_path / "in", tmp_path / "w", SMALL)
    assert sum(produced) <= 1_000_000 + (1 << 20)  # one step beyond the limit, not all of it


def test_an_ordinary_deflated_dicom_file_is_read(tmp_path):
    noise = np.random.default_rng(0).integers(0, 900, (1000, 1000), dtype=np.int16)
    _deflated(tmp_path, noise)
    assert len(discover(tmp_path / "in", tmp_path / "w", SMALL).files) == 1


# -- one volume, and no axis taken for another -------------------------------------------------------


def _save(path, shape):
    data = np.arange(np.prod(shape), dtype=np.int16).reshape(shape)
    image = nib.Nifti1Image(data, np.diag([1.0, 2.0, 3.0, 1.0]))
    image.header.set_xyzt_units("mm")
    nib.save(image, path)
    return data


@pytest.mark.parametrize(
    "shape", [(20, 20, 1, 12), (20, 1, 18, 12), (1, 20, 18, 12), (20, 18, 12, 2)]
)
def test_a_series_of_volumes_is_not_taken_for_a_volume(tmp_path, shape):
    (tmp_path / "in").mkdir()
    _save(tmp_path / "in" / "a.nii", shape)
    (stack,) = stacks(tmp_path)
    assert not stack.usable
    assert gate(stack, "one_volume").stops_pipeline
    with pytest.raises(ValueError, match="3D"):
        load_nifti(tmp_path / "in" / "a.nii")


@pytest.mark.parametrize("shape", [(20, 18, 12), (20, 18, 12, 1), (20, 18, 12, 1, 1)])
def test_empty_axes_after_the_third_are_dropped(tmp_path, shape):
    (tmp_path / "in").mkdir()
    data = _save(tmp_path / "in" / "a.nii", shape)
    (stack,) = stacks(tmp_path)
    assert stack.usable
    volume = load_nifti(tmp_path / "in" / "a.nii")
    assert np.array_equal(volume.data, data.reshape(20, 18, 12))
    assert volume.spacing == pytest.approx((1.0, 2.0, 3.0))


@pytest.mark.parametrize("shape", [(20, 18, 1), (1, 18, 12), (20, 1, 12, 1)])
def test_a_volume_one_voxel_thin_keeps_its_three_axes(tmp_path, shape):
    data = _save(tmp_path / "a.nii", shape)
    volume = load_nifti(tmp_path / "a.nii")
    assert volume.shape == shape[:3]
    assert np.array_equal(volume.data, data.reshape(shape[:3]))
