"""Thick slices on their way to the model and back: every slice gets the label found at its own place."""

import importlib.util

import numpy as np
import pytest

from trasluz.core.volume import Volume
from trasluz.segment.handover import hand_over, samples_per_slice

MODEL_MM = 1.5
#: Slice interval in mm and number of slices.
THICK = [(4.5, 23), (5.0, 17), (3.3, 15), (4.0, 12), (6.0, 11)]


def ramp(interval, count, axis=2, dtype=np.float32):
    """Every voxel holds its place along the slices, in mm from the first one."""
    shape = [6, 7, 8]
    shape[axis] = count
    place = np.arange(count, dtype=np.float64) * interval
    data = np.broadcast_to(np.moveaxis(place[:, None, None], 0, axis), shape).astype(dtype)
    spacing = np.ones(3)
    spacing[axis] = interval
    affine = np.diag([*spacing, 1.0])
    affine[:3, 3] = [-30.0, 12.0, 5.0]
    return Volume(np.ascontiguousarray(data), affine)


def mismatch_mm(interval, count):
    """TotalSegmentator's own two ways, from its code: out with the end samples in place, back with the
    edges in place. For each sample the distance between where its label is read and where it lies."""
    fine = round(count * interval / MODEL_MM)
    read = (np.arange(count) + 0.5) * fine / count - 0.5
    return (read * (count - 1) / (fine - 1) - np.arange(count)) * interval


@pytest.mark.parametrize(("interval", "count"), THICK)
def test_the_way_there_and_back_no_longer_moves_a_label(interval, count):
    # As the images are, the ends are off by half the difference between interval and grid.
    before = np.abs(mismatch_mm(interval, count))
    assert before.max() == pytest.approx((interval - MODEL_MM) / 2, rel=0.08)
    handed = hand_over(ramp(interval, count), MODEL_MM)
    at_slices = np.arange(count) * handed.per_slice + handed.per_slice // 2
    after = np.abs(mismatch_mm(handed.spacing_mm, count * handed.per_slice)[at_slices])
    assert after.max() < 0.26 and after.max() < before.max() / 3


@pytest.mark.parametrize("axis", [0, 1, 2])
@pytest.mark.parametrize(("interval", "count"), THICK)
def test_the_slices_of_the_scan_stay_what_and_where_they_are(interval, count, axis):
    scan = ramp(interval, count, axis)
    handed = hand_over(scan, MODEL_MM)
    n = handed.per_slice
    assert n % 2 == 1 and handed.images.shape[axis] == n * count
    assert np.allclose(handed.at_the_slices(handed.images.data), scan.data, atol=1e-3 * interval)
    first = np.zeros(3)
    first[axis] = n // 2
    assert np.allclose(handed.images.index_to_patient(first), scan.index_to_patient(np.zeros(3)))
    assert handed.images.spacing[axis] == pytest.approx(interval / n)


def test_what_lies_between_is_at_its_place_and_within_the_values_of_the_scan():
    scan = ramp(4.5, 23)
    fine = hand_over(scan, MODEL_MM).images
    place = fine.affine[2, 2] * np.arange(fine.shape[2]) + fine.affine[2, 3] - scan.affine[2, 3]
    middle = slice(9, -9)  # a cubic needs a few slices on both sides
    assert np.allclose(fine.data[3, 3, middle], place[middle], atol=0.02)
    assert fine.data.min() >= scan.data.min() and fine.data.max() <= scan.data.max()


def test_whole_numbers_stay_whole_numbers():
    scan = ramp(4.5, 23, dtype=np.int16)
    assert hand_over(scan, MODEL_MM).images.data.dtype == np.int16


@pytest.mark.parametrize(("interval", "n"), [(1.0, 1), (1.5, 1), (2.2, 1), (3.0, 3), (4.5, 3), (6.0, 5), (7.5, 5)])
def test_samples_per_slice(interval, n):
    assert samples_per_slice(interval, MODEL_MM) == n


def test_thin_slices_are_handed_over_as_they_are():
    scan = ramp(1.0, 40)
    handed = hand_over(scan, MODEL_MM)
    assert handed.images is None
    assert handed.record["handed_over"] == "as_they_are"
    assert np.array_equal(handed.at_the_slices(scan.data), scan.data)


@pytest.mark.skipif(not importlib.util.find_spec("totalsegmentator"), reason="needs TotalSegmentator")
def test_totalsegmentators_own_code_still_does_what_is_said_here():
    import nibabel as nib
    from totalsegmentator.resampling import change_spacing

    scan = ramp(4.5, 23)
    out = change_spacing(nib.Nifti1Image(scan.data, scan.affine), MODEL_MM, order=1, dtype=np.float32, nr_cpus=1)
    expected = np.arange(out.shape[2]) * 22 / (out.shape[2] - 1) * 4.5
    assert np.allclose(out.get_fdata()[3, 3], expected, atol=0.01)
