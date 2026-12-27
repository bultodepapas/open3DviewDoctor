"""Stacks with known geometry land at the right place; broken ones are stopped by a named check."""

import nibabel as nib
import numpy as np
import pytest
import synthetic_dicom as sd
from pydicom.uid import JPEG2000, JPEG2000Lossless, JPEGBaseline8Bit, generate_uid

from trasluz.core.gates import Outcome
from trasluz.core.hashing import verify_sidecar
from trasluz.core.volume import load_nifti
from trasluz.ingest import StudyRecord, ingest_study
from trasluz.ingest.second_reader import find_dcm2niix


def outcome(stack, check):
    return {g.check: g.outcome for g in stack.gates}.get(check)


def failures(stack):
    return {g.check for g in stack.gates if g.stops_pipeline}


def warnings(stack):
    return {g.check for g in stack.gates if g.outcome is Outcome.WARN}


def only_stack(study):
    ((_, stack),) = study.stacks()
    return stack


def ingest(tmp_path, **kw):
    return ingest_study(tmp_path / "in", tmp_path / "out", **kw)


# -- known geometry ---------------------------------------------------------

# LPS position of the marker (column 7, row 5, slice 3), worked out by hand from the origin
# (-30, -40, 50), 0.5 mm between columns, 0.8 mm between rows and 2 mm between slices.
MARKERS = {
    "axial": (sd.AXIAL, (-30 + 3.5, -40 + 4.0, 50 + 6.0)),
    "sagittal": (sd.SAGITTAL, (-30 - 6.0, -40 + 3.5, 50 - 4.0)),
    "coronal": (sd.CORONAL, (-30 + 3.5, -40 + 6.0, 50 - 4.0)),
}


@pytest.mark.parametrize("plane", MARKERS)
@pytest.mark.parametrize("encoding", ["classic", "multi-frame"])
def test_marker_lands_at_its_patient_position(tmp_path, plane, encoding):
    axes, expected = MARKERS[plane]
    slices = sd.regular(axes)
    if encoding == "classic":
        sd.write_classic(slices, tmp_path / "in")
    else:
        sd.write_enhanced([slices], tmp_path / "in" / "a")
    study = ingest(tmp_path)
    stack = only_stack(study)
    assert stack.usable, failures(stack)
    assert study.series[0].encoding == encoding
    assert stack.orientation == plane
    assert stack.shape == (24, 20, 12)
    assert stack.voxel_size_mm == pytest.approx((0.5, 0.8, 2.0), abs=1e-6)
    v = load_nifti(tmp_path / "out" / stack.volume_file)
    index = np.unravel_index(np.argmax(v.data), v.shape)
    assert np.allclose(v.index_to_patient(index), expected, atol=1e-4)


def test_oblique_marker(tmp_path):
    a, b = np.radians(40), np.radians(45)
    row = np.array([np.cos(a), np.sin(a), 0])
    col = np.array([-np.sin(a) * np.cos(b), np.cos(a) * np.cos(b), np.sin(b)])
    slices = sd.regular((tuple(row), tuple(col)))
    sd.write_classic(slices, tmp_path / "in")
    stack = only_stack(ingest(tmp_path))
    assert stack.usable
    assert stack.orientation == "oblique"
    v = load_nifti(tmp_path / "out" / stack.volume_file)
    expected = np.array([-30, -40, 50]) + 3.5 * row + 4.0 * col + 6.0 * np.cross(row, col)
    assert np.allclose(
        v.index_to_patient(np.unravel_index(np.argmax(v.data), v.shape)), expected, atol=1e-3
    )


def test_descending_acquisition_gives_the_same_volume(tmp_path):
    slices = sd.regular()
    flipped = sd.Slices(slices.pixels[::-1], slices.positions[::-1], slices.axes)
    sd.write_classic(slices, tmp_path / "a")
    sd.write_classic(flipped, tmp_path / "b")
    ingest_study(tmp_path / "a", tmp_path / "oa")
    ingest_study(tmp_path / "b", tmp_path / "ob")
    a, b = (load_nifti(tmp_path / o / "volumes" / "s01-1.nii.gz") for o in ("oa", "ob"))
    assert np.array_equal(a.data, b.data)
    assert np.allclose(a.affine, b.affine)
    assert a.determinant > 0


def test_ct_becomes_hounsfield_and_stays_integer(tmp_path):
    slices = sd.regular()
    sd.write_classic(slices, tmp_path / "in", sd.ct())
    stack = only_stack(ingest(tmp_path))
    assert stack.value_units == "HU"
    v = load_nifti(tmp_path / "out" / stack.volume_file)
    assert v.data.dtype == np.int16
    assert np.array_equal(v.data.transpose(2, 1, 0), slices.pixels - 1024)


def test_ct_without_rescale_is_flagged(tmp_path):
    sd.write_classic(sd.regular(), tmp_path / "in", sd.ct(RescaleSlope=None, RescaleIntercept=None))
    stack = only_stack(ingest(tmp_path))
    assert "ct_rescale_present" in warnings(stack)
    assert stack.value_units == "arbitrary"


def test_rescale_that_varies_between_slices(tmp_path):
    slices = sd.regular()
    datasets = sd.classic_datasets(slices, sd.Tags("PT", "1.2.840.10008.5.1.4.1.1.128"))
    for k, ds in enumerate(datasets):
        ds.RescaleSlope, ds.RescaleIntercept = 0.5 + 0.25 * k, 0
    sd.write_all(datasets, tmp_path / "in")
    stack = only_stack(ingest(tmp_path, second_reader=False))
    v = load_nifti(tmp_path / "out" / stack.volume_file)
    slopes = 0.5 + 0.25 * np.arange(12)
    assert np.allclose(v.data.transpose(2, 1, 0), slices.pixels * slopes[:, None, None])


def test_enhanced_rescale_is_applied(tmp_path):
    slices = sd.regular()
    sd.write_enhanced([slices], tmp_path / "in" / "a", slope=2.5, intercept=5.0)
    stack = only_stack(ingest(tmp_path))
    v = load_nifti(tmp_path / "out" / stack.volume_file)
    assert np.allclose(v.data.transpose(2, 1, 0), slices.pixels * 2.5 + 5.0)


# -- splitting --------------------------------------------------------------


def _five_groups():
    angles = (-18, -9, 2, 11, 24)
    return [
        sd.regular(
            sd.turned(a), n=5, origin=(-30, -40, 200 - 35 * g), step=4.4, seed=g, thickness=4.0
        )
        for g, a in enumerate(angles)
    ]


@pytest.mark.parametrize("encoding", ["classic", "multi-frame"])
def test_five_angled_groups_become_five_stacks(tmp_path, encoding):
    groups = _five_groups()
    if encoding == "classic":
        tags = sd.Tags()
        for g, slices in enumerate(groups):
            sd.write_classic(slices, tmp_path / "in", tags, prefix=f"g{g}")
    else:
        sd.write_enhanced(groups, tmp_path / "in" / "a", slope=1, intercept=0)
    study = ingest(tmp_path)
    assert len(study.series) == 1
    stacks = study.series[0].stacks
    assert len(stacks) == 5
    # Stacks are listed from the head down, as the groups were defined.
    for slices, stack in zip(groups, stacks, strict=True):
        assert stack.usable, failures(stack)
        assert "series_is_one_stack" in warnings(stack)
        assert stack.slice_spacing_mm == pytest.approx(4.4, abs=1e-4)
        v = load_nifti(tmp_path / "out" / stack.volume_file)
        assert np.array_equal(v.data.transpose(2, 1, 0), slices.pixels)
        assert np.allclose(v.origin, slices.positions[0], atol=1e-4)


@pytest.mark.parametrize("stack_ids", [False, True])
def test_parallel_groups_shifted_sideways_are_separated(tmp_path, stack_ids):
    groups = [
        sd.regular(sd.turned(12), n=5, origin=o, step=4.4, seed=g)
        for g, o in enumerate([(-30, -40, 200), (-30, -52, 160)])
    ]
    sd.write_enhanced(groups, tmp_path / "in" / "a", slope=1, intercept=0, stack_ids=stack_ids)
    study = ingest(tmp_path)
    assert [k.n_slices for _, k in study.stacks()] == [5, 5]
    assert all(k.usable for _, k in study.stacks())


def test_two_echoes_at_the_same_positions_are_separated(tmp_path):
    tags = sd.Tags()
    for n, te in enumerate((10.0, 90.0)):
        tags.extra = {"EchoTime": te}
        sd.write_classic(sd.regular(seed=n), tmp_path / "in", tags, prefix=f"e{n}")
    study = ingest(tmp_path)
    assert [k.n_slices for _, k in study.stacks()] == [12, 12]
    assert all(k.usable for _, k in study.stacks())


# -- broken input -----------------------------------------------------------


def drop(slices, k):
    keep = [i for i in range(len(slices.positions)) if i != k]
    return sd.Slices(slices.pixels[keep], [slices.positions[i] for i in keep], slices.axes)


@pytest.mark.parametrize("encoding", ["classic", "multi-frame"])
def test_missing_slice_stops(tmp_path, encoding):
    slices = drop(sd.regular(), 6)
    if encoding == "classic":
        sd.write_classic(slices, tmp_path / "in")
    else:
        sd.write_enhanced([slices], tmp_path / "in" / "a")
    stack = only_stack(ingest(tmp_path))
    assert not stack.usable
    assert "no_missing_slices" in failures(stack)
    gate = next(g for g in stack.gates if g.check == "no_missing_slices")
    assert gate.values["n_missing"] == 1
    assert stack.volume_file is None
    assert not list((tmp_path / "out" / "volumes").iterdir())


def test_duplicated_slice_stops(tmp_path):
    slices = sd.regular()
    tags = sd.Tags()
    sd.write_classic(slices, tmp_path / "in", tags)
    again = sd.Slices(slices.pixels[4:5] + 1, slices.positions[4:5], slices.axes)
    sd.write_classic(again, tmp_path / "in", tags, prefix="again")
    stack = only_stack(ingest(tmp_path))
    assert "slice_positions_unique" in failures(stack)


def test_identical_copies_of_a_file_count_once(tmp_path):
    paths = sd.write_classic(sd.regular(), tmp_path / "in")
    (tmp_path / "in" / "copy").write_bytes(paths[0].read_bytes())
    study = ingest(tmp_path)
    assert only_stack(study).usable
    assert study.skipped == {"identical copy": 1}


def test_uneven_spacing_stops(tmp_path):
    slices = sd.regular()
    slices.positions[5] = slices.positions[5] + np.array([0, 0, 0.5])
    sd.write_classic(slices, tmp_path / "in")
    assert "slice_spacing_uniform" in failures(only_stack(ingest(tmp_path)))


def test_positions_rounded_to_one_decimal_pass(tmp_path):
    slices = sd.regular(step=0.625, thickness=0.625, spacing=(0.5, 0.5))
    slices.positions = [np.round(p, 1) for p in slices.positions]
    sd.write_classic(slices, tmp_path / "in")
    stack = only_stack(ingest(tmp_path))
    assert stack.usable, failures(stack)


def test_tilted_gantry_stops(tmp_path):
    # 15 degrees: each 2 mm step moves the slice sideways by 2 * tan(15).
    sd.write_classic(sd.regular(shear=(0.0, 2 * np.tan(np.radians(15)))), tmp_path / "in", sd.ct())
    stack = only_stack(ingest(tmp_path))
    assert failures(stack) == {"slice_step_along_normal"}
    gate = next(g for g in stack.gates if g.check == "slice_step_along_normal")
    assert gate.values["tilt_deg"] == pytest.approx(15.0, abs=0.01)


def test_mixed_matrix_sizes_stop(tmp_path):
    tags = sd.Tags()
    sd.write_classic(sd.regular(n=6), tmp_path / "in", tags)
    sd.write_classic(
        sd.regular(n=6, rows=22, origin=(-30, -40, 62)), tmp_path / "in", tags, prefix="y"
    )
    assert "matrix_size_uniform" in failures(only_stack(ingest(tmp_path)))


def test_mixed_pixel_spacing_stops(tmp_path):
    datasets = sd.classic_datasets(sd.regular(), sd.Tags())
    datasets[4].PixelSpacing = [0.8, 0.52]
    sd.write_all(datasets, tmp_path / "in")
    assert "pixel_spacing_uniform" in failures(only_stack(ingest(tmp_path)))


def test_axes_that_are_not_perpendicular_stop(tmp_path):
    slices = sd.regular(((1.0, 0.0, 0.0), (0.01, 0.99995, 0.0)))
    sd.write_classic(slices, tmp_path / "in")
    assert "in_plane_axes_orthonormal" in failures(only_stack(ingest(tmp_path)))


def test_missing_scale_stops(tmp_path):
    sd.write_classic(sd.regular(), tmp_path / "in", sd.Tags(extra={"PixelSpacing": None}))
    stack = only_stack(ingest(tmp_path))
    assert failures(stack) == {"scale_present"}
    assert not stack.scale_confirmed


def test_too_few_slices_stop(tmp_path):
    sd.write_classic(sd.regular(n=2), tmp_path / "in")
    assert "enough_slices" in failures(only_stack(ingest(tmp_path)))


def test_two_frames_of_reference_stop(tmp_path):
    datasets = sd.classic_datasets(sd.regular(), sd.Tags())
    datasets[3].FrameOfReferenceUID = generate_uid()
    sd.write_all(datasets, tmp_path / "in")
    assert "one_frame_of_reference" in failures(only_stack(ingest(tmp_path)))


def test_localizer_stops(tmp_path):
    tags = sd.ct(ImageType=["ORIGINAL", "PRIMARY", "LOCALIZER"])
    sd.write_classic(sd.regular(), tmp_path / "in", tags)
    assert "not_a_localizer" in failures(only_stack(ingest(tmp_path)))


def test_blank_images_stop(tmp_path):
    slices = sd.regular()
    slices.pixels[:] = 7
    sd.write_classic(slices, tmp_path / "in")
    assert "pixels_not_blank" in failures(only_stack(ingest(tmp_path)))


def test_damaged_pixel_data_stops(tmp_path):
    datasets = sd.classic_datasets(sd.regular(), sd.Tags())
    datasets[2].PixelData = datasets[2].PixelData[:100]
    sd.write_all(datasets, tmp_path / "in")
    assert "pixels_decoded" in failures(only_stack(ingest(tmp_path)))


# -- flags that cap the tier ------------------------------------------------


def test_secondary_capture_without_geometry_stops(tmp_path):
    tags = sd.capture(ImagePositionPatient=None, ImageOrientationPatient=None, PixelSpacing=None)
    sd.write_classic(sd.regular(), tmp_path / "in", tags)
    stack = only_stack(ingest(tmp_path))
    assert "image_position_present" in failures(stack)
    assert "original_images" in warnings(stack)


def test_secondary_capture_with_geometry_is_capped(tmp_path):
    sd.write_classic(sd.regular(step=1.0, thickness=1.0), tmp_path / "in", sd.capture())
    stack = only_stack(ingest(tmp_path))
    assert stack.usable, failures(stack)
    assert "original_images" in warnings(stack)
    assert stack.tier_cap == "B"


def test_lossy_flag_is_capped(tmp_path):
    sd.write_classic(
        sd.regular(step=1.0, thickness=1.0), tmp_path / "in", sd.ct(LossyImageCompression="01")
    )
    stack = only_stack(ingest(tmp_path))
    assert stack.usable
    assert "lossless_pixels" in warnings(stack)
    assert stack.tier_cap == "B"


def test_clean_thin_stack_is_not_capped(tmp_path):
    sd.write_classic(sd.regular(step=1.0, thickness=1.0), tmp_path / "in", sd.ct())
    stack = only_stack(ingest(tmp_path))
    assert stack.tier_cap is None
    assert warnings(stack) == set()


@pytest.mark.parametrize(("step", "thickness"), [(4.4, 4.0), (1.2, 1.0), (1.0, 3.0)])
def test_gaps_and_thick_overlap_are_capped(tmp_path, step, thickness):
    sd.write_classic(sd.regular(step=step, thickness=thickness), tmp_path / "in")
    stack = only_stack(ingest(tmp_path))
    assert "slices_contiguous" in warnings(stack)
    assert stack.tier_cap == "B"
    assert stack.usable


@pytest.mark.parametrize("syntax", [JPEG2000, JPEGBaseline8Bit])
def test_lossy_transfer_syntaxes_are_recognised(syntax):
    from pydicom.dataset import Dataset

    from trasluz.ingest.frames import _is_lossy

    assert _is_lossy(Dataset(), str(syntax))


def test_compressed_jpeg2000(tmp_path):
    pytest.importorskip("pylibjpeg", reason="needed to encode the test images")
    slices = sd.regular(rows=64, cols=70)  # the encoder refuses images smaller than its tiles
    datasets = sd.classic_datasets(slices, sd.ct())
    for ds in datasets:
        ds.compress(JPEG2000Lossless, encoding_plugin="pylibjpeg")
    sd.write_all(datasets, tmp_path / "in")
    study = ingest(tmp_path)
    stack = only_stack(study)
    assert stack.usable, failures(stack)
    assert "JPEG 2000" in study.series[0].transfer_syntax
    assert outcome(stack, "lossless_pixels") is Outcome.PASS
    v = load_nifti(tmp_path / "out" / stack.volume_file)
    assert np.array_equal(v.data.transpose(2, 1, 0), slices.pixels - 1024)


def test_compressed_jpeg_lossless(tmp_path):
    """JPEG Lossless, the syntax of the lab study, encoded here with GDCM."""
    import gdcm

    slices = sd.regular()
    (tmp_path / "in").mkdir()
    for n, path in enumerate(sd.write_classic(slices, tmp_path / "raw", sd.ct())):
        reader = gdcm.ImageReader()
        reader.SetFileName(str(path))
        assert reader.Read()
        change = gdcm.ImageChangeTransferSyntax()
        change.SetTransferSyntax(gdcm.TransferSyntax(gdcm.TransferSyntax.JPEGLosslessProcess14_1))
        change.SetInput(reader.GetImage())
        assert change.Change()
        writer = gdcm.ImageWriter()
        writer.SetFileName(str(tmp_path / "in" / str(n)))
        writer.SetFile(reader.GetFile())
        writer.SetImage(change.GetOutput())
        assert writer.Write()
    study = ingest(tmp_path)
    stack = only_stack(study)
    assert stack.usable, failures(stack)
    assert "JPEG Lossless" in study.series[0].transfer_syntax
    v = load_nifti(tmp_path / "out" / stack.volume_file)
    assert np.array_equal(v.data.transpose(2, 1, 0), slices.pixels - 1024)


# -- second reader ----------------------------------------------------------


def test_second_reader_agrees_on_a_classic_series(tmp_path):
    sd.write_classic(sd.regular(sd.turned(17)), tmp_path / "in", sd.ct())
    stack = only_stack(ingest(tmp_path))
    gates = {g.check: g for g in stack.gates}
    assert gates["second_reader_geometry"].outcome is Outcome.PASS
    assert gates["second_reader_geometry"].values["largest_corner_distance_mm"] < 1e-3
    assert gates["second_reader_pixels"].outcome is Outcome.PASS
    assert gates["second_reader_pixels"].values["largest_difference"] == 0


def _stack_and_volume(tmp_path):
    from trasluz.ingest.discover import discover
    from trasluz.ingest.frames import read_image
    from trasluz.ingest.pixels import load_volume
    from trasluz.ingest.stacks import group_series

    sd.write_classic(sd.regular(), tmp_path / "in", sd.ct())
    found = discover(tmp_path / "in", tmp_path / "w")
    (series,) = group_series([read_image(f) for f in found.files])
    (stack,) = series.stacks
    return stack, load_volume(stack)[0]


@pytest.mark.parametrize("fault", ["shifted", "mirrored", "wrong value"])
def test_second_reader_catches_a_fault_in_ours(tmp_path, fault):
    from trasluz.core.volume import Volume
    from trasluz.ingest.second_reader import cross_check

    stack, volume = _stack_and_volume(tmp_path)
    data, affine = volume.data.copy(), volume.affine.copy()
    if fault == "shifted":
        affine[2, 3] += 1.0
    elif fault == "mirrored":
        data = data[::-1]
    else:
        data[2, 3, 4] += 1
    gates = {g.check: g for g in cross_check(stack, Volume(data, affine), series_was_split=False)}
    name = "second_reader_geometry" if fault == "shifted" else "second_reader_pixels"
    assert gates[name].stops_pipeline


def test_enhanced_without_dcm2niix_is_not_run(tmp_path, monkeypatch):
    monkeypatch.setenv("TRASLUZ_DCM2NIIX", "no-such-program")
    sd.write_enhanced([sd.regular()], tmp_path / "in" / "a")
    stack = only_stack(ingest(tmp_path))
    assert stack.usable
    assert outcome(stack, "second_reader_geometry") is Outcome.NOT_RUN
    assert outcome(stack, "second_reader_pixels") is Outcome.NOT_RUN


@pytest.mark.skipif(find_dcm2niix() is None, reason="dcm2niix is not installed")
def test_dcm2niix_agrees_on_a_classic_ct(tmp_path):
    from trasluz.ingest.second_reader import _with_dcm2niix

    stack, volume = _stack_and_volume(tmp_path)
    gates = _with_dcm2niix(stack, volume, series_was_split=False)
    assert [g.outcome for g in gates] == [Outcome.PASS, Outcome.PASS]


# -- records ----------------------------------------------------------------


def test_no_identifier_reaches_any_output(tmp_path):
    tags = sd.Tags()
    sd.write_classic(sd.regular(), tmp_path / "in", tags)
    ingest(tmp_path)
    texts = [(tmp_path / "out" / "study.json").read_bytes()]
    for path in (tmp_path / "out" / "volumes").glob("*.nii.gz"):
        texts.append(bytes(nib.load(path).header.binaryblock))
    secrets = (
        sd.SECRET,
        sd.SECRET_ID,
        sd.SECRET_TEXT,
        sd.SECRET_DATE,
        tags.study_uid,
        tags.series_uid,
    )
    for text in texts:
        for secret in (*secrets, tags.frame_of_reference, str(tmp_path)):
            assert secret.encode() not in text


def test_record_and_volumes_are_hashed_and_reload(tmp_path):
    sd.write_classic(sd.regular(), tmp_path / "in")
    study = ingest(tmp_path)
    stack = only_stack(study)
    assert verify_sidecar(tmp_path / "out" / stack.volume_file) == stack.volume_sha256
    verify_sidecar(tmp_path / "out" / "study.json")
    assert StudyRecord.load(tmp_path / "out" / "study.json") == study


def test_two_people_stop_the_study(tmp_path):
    sd.write_classic(sd.regular(), tmp_path / "in", sd.Tags())
    sd.write_classic(sd.regular(), tmp_path / "in", sd.Tags(patient_id="another"), prefix="y")
    study = ingest(tmp_path)
    assert [g.check for g in study.study_gates if g.stops_pipeline] == ["one_person"]
    assert study.series == []


def test_images_without_identity_do_not_count_as_another_person(tmp_path):
    sd.write_classic(sd.regular(), tmp_path / "in", sd.Tags())
    blank = sd.Tags(patient_id="", extra={"PatientBirthDate": ""})
    sd.write_classic(sd.regular(), tmp_path / "in", blank, prefix="y")
    assert len(ingest(tmp_path).series) == 2


@pytest.mark.skipif(find_dcm2niix() is None, reason="dcm2niix is not installed")
@pytest.mark.parametrize("axes", [sd.AXIAL, sd.SAGITTAL, sd.CORONAL, sd.turned(17)])
def test_dcm2niix_agrees_on_a_multiframe_object(tmp_path, axes):
    sd.write_enhanced([sd.regular(axes)], tmp_path / "in" / "a")
    stack = only_stack(ingest(tmp_path))
    assert outcome(stack, "second_reader_geometry") is Outcome.PASS
    assert outcome(stack, "second_reader_pixels") is Outcome.PASS
