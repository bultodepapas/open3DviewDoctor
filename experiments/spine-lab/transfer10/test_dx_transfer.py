"""Synthetic DICOM radiographs only."""

import json
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from pydicom.dataset import Dataset, FileMetaDataset
from pydicom.uid import (
    ComputedRadiographyImageStorage,
    DigitalXRayImageStorageForPresentation,
    ExplicitVRLittleEndian,
    generate_uid,
)

sys.path.insert(0, str(Path(__file__).resolve().parent))
from dx import process

from trasluz.core.hashing import verify_sidecar


def _dicom(path, array, **attrs):
    d = Dataset()
    d.file_meta = FileMetaDataset()
    d.file_meta.TransferSyntaxUID = ExplicitVRLittleEndian
    d.Modality = "DX"
    d.SOPInstanceUID = generate_uid()
    d.SOPClassUID = (
        ComputedRadiographyImageStorage
        if attrs.get("Modality") == "CR"
        else DigitalXRayImageStorageForPresentation
    )
    d.PatientName = "Synthetic^Canary"
    d.PatientID = "PRIVATE_TOKEN"
    d.StudyDescription = "PRIVATE_TOKEN"
    d.SamplesPerPixel = 1
    d.Rows, d.Columns = array.shape
    d.PhotometricInterpretation = "MONOCHROME2"
    d.BitsAllocated = d.BitsStored = 16
    d.HighBit = 15
    d.PixelRepresentation = int(np.issubdtype(array.dtype, np.signedinteger))
    d.PixelData = array.tobytes()
    for key, value in attrs.items():
        setattr(d, key, value)
    d.save_as(path, enforce_file_format=True)
    return path


def _image(path):
    verify_sidecar(path)
    with Image.open(path) as image:
        assert image.mode == "L"
        assert not image.info
        return np.array(image)


def test_multiview_native_pixels_and_no_free_text(tmp_path):
    x = np.full((88, 120), 300, dtype=np.uint16)
    x[:, 60:] = 700
    settings = {"WindowCenter": 500, "WindowWidth": 1000, "PixelSpacing": [0.11, 0.10]}
    first = _dicom(
        tmp_path / "PRIVATE_TOKEN.dcm",
        x,
        ViewPosition="AP",
        PixelSpacingCalibrationType="FIDUCIAL",
        **settings,
    )
    second = _dicom(
        tmp_path / "second.dcm",
        x,
        ViewPosition="PRIVATE_TOKEN",
        Modality="CR",
        BurnedInAnnotation="NO",
        **settings,
    )
    before = first.read_bytes()
    out = tmp_path / "views"
    rows = process([first, second], out)
    assert first.read_bytes() == before
    assert "PRIVATE_TOKEN" not in json.dumps(rows)
    assert len(list(out.iterdir())) == 12
    assert [r["view"] for r in rows] == ["AP", "unknown"]
    assert [r["modality"] for r in rows] == ["DX", "CR"]
    assert [r["burned_in"] for r in rows] == ["unknown", "no"]
    assert rows[0]["pitch_mm"] == [0.10, 0.11]
    assert rows[1]["pitch_mm"] is None
    for r in rows:
        assert r["size"] == r["original_size"] == [120, 88]
        original, edges, detail = [_image(out / r[k]) for k in ("file", "edges", "detail")]
        assert original.shape == edges.shape == detail.shape == x.shape
        assert set(np.unique(edges)) == {0, 255}
        assert np.max(abs(np.where(edges)[1] - 59.5)) < 2
        assert 0 < r["edge_pct"] == pytest.approx(100 * (edges > 0).mean())
        assert detail[40, 59] < original[40, 59] < original[40, 60] < detail[40, 60]
    with pytest.raises(FileExistsError):
        process([first], out)


@pytest.mark.parametrize(
    "metadata, expected, calibration",
    [
        ({}, None, "unknown"),
        ({"ImagerPixelSpacing": [0.21, 0.20]}, None, "detector_only"),
        ({"NominalScannedPixelSpacing": [0.1, 0.1]}, None, "scanner_only"),
        ({"ImagerPixelSpacing": [0.2, 0.2], "PixelSpacing": [0.2, 0.2]}, None, "detector_only"),
        (
            {"ImagerPixelSpacing": [0.2, 0.2], "PixelSpacing": [0.11, 0.1]},
            [0.1, 0.11],
            "corrected_unspecified",
        ),
        (
            {"PixelSpacingCalibrationType": "GEOMETRY", "PixelSpacing": [0.12, 0.1]},
            [0.1, 0.12],
            "geometry",
        ),
    ],
)
def test_spacing_separates_calibration_from_detector(tmp_path, metadata, expected, calibration):
    path = _dicom(tmp_path / "input", np.ones((32, 48), np.uint16), **metadata)
    (row,) = process([path], tmp_path / "out")
    assert row["calibration"] == calibration
    assert row["pitch_mm"] == expected
    if "ImagerPixelSpacing" in metadata:
        assert row["detector_pitch_mm"] == metadata["ImagerPixelSpacing"][::-1]
    assert row["edge_pct"] == 0


@pytest.mark.parametrize("shape", [None, "", "INVERSE"])
def test_mono1_inverts_once_after_modality_and_first_window(tmp_path, shape):
    x = np.array([[-100, -10, 0, 10, 20]], np.int16)
    options = {"PresentationLUTShape": shape} if shape is not None else {}
    path = _dicom(
        tmp_path / "input",
        x,
        PhotometricInterpretation="MONOCHROME1",
        PixelPaddingValue=-100,
        RescaleSlope=2,
        RescaleIntercept=10,
        WindowCenter=[10, 99],
        WindowWidth=[40, 5],
        VOILUTFunction="LINEAR_EXACT",
        **options,
    )
    out = tmp_path / "out"
    (row,) = process([path], out)
    np.testing.assert_array_equal(_image(out / row["file"]), [[0, 255, 128, 0, 0]])
    assert row["inverted"] and row["valid_pct"] == 80


def test_table_takes_priority_over_window_and_clips_without_wrapping(tmp_path):
    lut = Dataset()
    lut.LUTDescriptor = [4, 10, 8]
    lut.LUTData = np.array([0, 36, 148, 255], dtype="<u2").tobytes()
    x = np.array([[0, 10, 11, 12, 13, 266]], np.uint16)
    path = _dicom(tmp_path / "input", x, VOILUTSequence=[lut], WindowCenter=1, WindowWidth=1)
    out = tmp_path / "out"
    (row,) = process([path], out)
    assert row["voi"] == "lut"
    np.testing.assert_array_equal(_image(out / row["file"]), [[0, 0, 36, 148, 255, 255]])


@pytest.mark.parametrize(
    "options, expected",
    [
        ({"WindowCenter": 1, "WindowWidth": 1}, [0, 255, 255]),
        ({"VOILUTFunction": "SIGMOID", "WindowCenter": 1, "WindowWidth": 2}, [30, 128, 225]),
        ({}, [0, 128, 255]),
    ],
)
def test_threshold_sigmoid_and_percentile_windows(tmp_path, options, expected):
    path = _dicom(tmp_path / "input", np.array([[0, 1, 2]], np.uint16), **options)
    out = tmp_path / "out"
    (row,) = process([path], out)
    np.testing.assert_array_equal(_image(out / row["file"]), [expected])


def test_padding_range_and_shutter_are_excluded_from_all_outputs(tmp_path):
    x = np.full((80, 96), 600, np.uint16)
    x[:, :10] = 4094
    x[:, 10:20] = 4095
    x[:, 88:] = 10
    path = _dicom(
        tmp_path / "input",
        x,
        PixelPaddingValue=4095,
        PixelPaddingRangeLimit=4094,
        ShutterShape="RECTANGULAR",
        ShutterLeftVerticalEdge=1,
        ShutterRightVerticalEdge=88,
        ShutterUpperHorizontalEdge=1,
        ShutterLowerHorizontalEdge=80,
    )
    out = tmp_path / "out"
    (row,) = process([path], out)
    assert row["edge_pct"] == 0
    assert row["valid_pct"] == pytest.approx(100 * 68 / 96)
    for key in ("file", "detail"):
        y = _image(out / row[key])
        assert not y[:, :20].any() and not y[:, 88:].any()
        np.testing.assert_array_equal(y[:, 20:88], 128)


@pytest.mark.parametrize(
    "metadata",
    [
        {"Modality": "MR"},
        {"NumberOfFrames": 2},
        {"SamplesPerPixel": 3},
        {"PhotometricInterpretation": "PALETTE COLOR"},
        {"BurnedInAnnotation": "YES"},
        {"PixelPaddingValue": 0},
        {"WindowWidth": 0, "WindowCenter": 1},
    ],
)
def test_invalid_view_leaves_no_partial_batch(tmp_path, metadata):
    pixels = np.zeros((32, 32), np.uint16)
    good = _dicom(tmp_path / "good", pixels)
    bad = _dicom(tmp_path / "bad", pixels, **metadata)
    out = tmp_path / "out"
    with pytest.raises(ValueError):
        process([good, bad], out)
    assert not list(out.iterdir())


def test_output_path_cannot_overwrite_original(tmp_path):
    original = _dicom(tmp_path / "view-001.png", np.ones((32, 32), np.uint16))
    before = original.read_bytes()
    with pytest.raises(FileExistsError):
        process([original], tmp_path)
    assert before == original.read_bytes()
