"""Small DICOM files written from arrays defined in the tests. No real data."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from pydicom.dataset import Dataset, FileDataset, FileMetaDataset
from pydicom.sequence import Sequence
from pydicom.uid import (
    CTImageStorage,
    EnhancedMRImageStorage,
    ExplicitVRLittleEndian,
    MRImageStorage,
    SecondaryCaptureImageStorage,
    generate_uid,
)

SECRET = "SECRET^NAME"
SECRET_ID = "ID-55512345"
SECRET_TEXT = "private description"
SECRET_DATE = "19010203"

AXIAL = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0))
SAGITTAL = ((0.0, 1.0, 0.0), (0.0, 0.0, -1.0))
CORONAL = ((1.0, 0.0, 0.0), (0.0, 0.0, -1.0))


def turned(angle_deg: float):
    """Axial slices turned about the patient's left-right axis."""
    a = np.radians(angle_deg)
    return (1.0, 0.0, 0.0), (0.0, float(np.cos(a)), float(np.sin(a)))


@dataclass
class Slices:
    """Stored pixels as (slice, row, column) and the LPS position of each slice's first pixel."""

    pixels: np.ndarray
    positions: list[np.ndarray]
    axes: tuple
    spacing: tuple[float, float] = (0.8, 0.5)  # between rows, between columns
    thickness: float = 2.0


def regular(
    axes=AXIAL,
    n=12,
    rows=20,
    cols=24,
    origin=(-30.0, -40.0, 50.0),
    step=2.0,
    shear=(0.0, 0.0),
    seed=0,
    **kw,
) -> Slices:
    """A noise stack with one very bright marker voxel at column 7, row 5, slice 3."""
    row, col = np.array(axes[0]), np.array(axes[1])
    normal = np.cross(row, col)
    pixels = np.random.default_rng(seed).integers(0, 900, size=(n, rows, cols), dtype=np.int16)
    if n > 3:
        pixels[3, 5, 7] = 3000
    positions = [
        np.array(origin) + k * (step * normal + shear[0] * row + shear[1] * col) for k in range(n)
    ]
    return Slices(pixels, positions, axes, **kw)


@dataclass
class Tags:
    modality: str = "MR"
    sop_class: str = MRImageStorage
    series_uid: str = field(default_factory=generate_uid)
    study_uid: str = field(default_factory=generate_uid)
    frame_of_reference: str = field(default_factory=generate_uid)
    series_number: int = 1
    patient_id: str = SECRET_ID
    extra: dict = field(default_factory=dict)


def ct(**extra) -> Tags:
    return Tags("CT", CTImageStorage, extra={"RescaleSlope": 1, "RescaleIntercept": -1024, **extra})


def capture(**extra) -> Tags:
    return Tags(
        "OT", SecondaryCaptureImageStorage, extra={"ImageType": ["DERIVED", "SECONDARY"], **extra}
    )


def _base(tags: Tags, pixels: np.ndarray, instance: int) -> FileDataset:
    meta = FileMetaDataset()
    meta.MediaStorageSOPClassUID = tags.sop_class
    meta.MediaStorageSOPInstanceUID = generate_uid()
    meta.TransferSyntaxUID = ExplicitVRLittleEndian
    ds = FileDataset(None, {}, file_meta=meta, preamble=b"\0" * 128)
    ds.SOPClassUID, ds.SOPInstanceUID = tags.sop_class, meta.MediaStorageSOPInstanceUID
    ds.PatientName, ds.PatientID, ds.PatientBirthDate = SECRET, tags.patient_id, SECRET_DATE
    ds.StudyDate, ds.InstitutionName, ds.SeriesDescription = SECRET_DATE, SECRET, SECRET_TEXT
    ds.StudyInstanceUID, ds.SeriesInstanceUID = tags.study_uid, tags.series_uid
    ds.FrameOfReferenceUID, ds.SeriesNumber = tags.frame_of_reference, tags.series_number
    ds.Modality, ds.InstanceNumber = tags.modality, instance
    ds.ImageType = ["ORIGINAL", "PRIMARY"]
    ds.Rows, ds.Columns = pixels.shape[-2:]
    ds.SamplesPerPixel, ds.PhotometricInterpretation = 1, "MONOCHROME2"
    ds.BitsAllocated, ds.BitsStored, ds.HighBit, ds.PixelRepresentation = 16, 16, 15, 1
    ds.PixelData = pixels.astype("<i2").tobytes()
    return ds


def _apply(ds: Dataset, extra: dict) -> None:
    for name, value in extra.items():
        if value is None:
            if name in ds:
                delattr(ds, name)
        else:
            setattr(ds, name, value)


def _ds(values) -> list[str]:
    return [f"{v:.8f}"[:16] for v in values]


def classic_datasets(s: Slices, tags: Tags) -> list[FileDataset]:
    out = []
    for k, position in enumerate(s.positions):
        ds = _base(tags, s.pixels[k], k + 1)
        ds.ImagePositionPatient = _ds(position)
        ds.ImageOrientationPatient = _ds([*s.axes[0], *s.axes[1]])
        ds.PixelSpacing = list(s.spacing)
        ds.SliceThickness = s.thickness
        # Deliberately wrong: the spacing must come from the positions.
        ds.SpacingBetweenSlices = 99.0
        _apply(ds, tags.extra)
        out.append(ds)
    return out


def write_all(datasets: list[FileDataset], folder: Path, prefix: str = "x") -> list[Path]:
    """Names run against the slice order, and carry no extension."""
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for k, ds in enumerate(datasets):
        path = folder / f"{prefix}{len(datasets) - k:04d}"
        ds.save_as(path, enforce_file_format=True)
        paths.append(path)
    return paths


def write_classic(
    s: Slices, folder: Path, tags: Tags | None = None, prefix: str = "x"
) -> list[Path]:
    return write_all(classic_datasets(s, tags or Tags()), folder, prefix)


def write_enhanced(
    groups: list[Slices],
    path: Path,
    tags: Tags | None = None,
    *,
    slope=2.0,
    intercept=5.0,
    stack_ids=False,
    shuffled=True,
) -> None:
    """One multi-frame file; the frames of all groups are interleaved in a shuffled order."""
    tags = tags or Tags(sop_class=EnhancedMRImageStorage)
    frames = [(g, s, k) for g, s in enumerate(groups) for k in range(len(s.positions))]
    if shuffled:
        frames = [frames[i] for i in np.random.default_rng(3).permutation(len(frames))]
    ds = _base(tags, np.stack([s.pixels[k] for _, s, k in frames]), 1)
    ds.NumberOfFrames = len(frames)
    measures, transform = Dataset(), Dataset()
    measures.PixelSpacing, measures.SliceThickness = list(groups[0].spacing), groups[0].thickness
    transform.RescaleSlope, transform.RescaleIntercept, transform.RescaleType = (
        slope,
        intercept,
        "US",
    )
    shared = Dataset()
    shared.PixelMeasuresSequence = Sequence([measures])
    shared.PixelValueTransformationSequence = Sequence([transform])
    ds.SharedFunctionalGroupsSequence = Sequence([shared])
    # The standard requires these; dcm2niix sorts the frames by them.
    ds.DimensionIndexSequence = Sequence([Dataset(), Dataset()])
    for item, tag in zip(ds.DimensionIndexSequence, (0x00209056, 0x00209057), strict=True):
        item.DimensionIndexPointer, item.FunctionalGroupPointer = tag, 0x00209111
    items = []
    for g, s, k in frames:
        place, plane, content, item = Dataset(), Dataset(), Dataset(), Dataset()
        place.ImagePositionPatient = _ds(s.positions[k])
        plane.ImageOrientationPatient = _ds([*s.axes[0], *s.axes[1]])
        content.StackID = str(g + 1) if stack_ids else "1"
        content.InStackPositionNumber = k + 1
        content.DimensionIndexValues = [g + 1, k + 1]
        item.PlanePositionSequence = Sequence([place])
        item.PlaneOrientationSequence = Sequence([plane])
        item.FrameContentSequence = Sequence([content])
        items.append(item)
    ds.PerFrameFunctionalGroupsSequence = Sequence(items)
    _apply(ds, tags.extra)
    path.parent.mkdir(parents=True, exist_ok=True)
    ds.save_as(path, enforce_file_format=True)
