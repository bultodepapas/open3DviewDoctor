"""Turn DICOM headers into plain frame descriptions: one per slice, classic or multi-frame.

Only the tags listed here are ever read. Patient identity is read for one purpose, to notice
that an input mixes several people, and is reduced to a digest at once.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pydicom
from pydicom.dataset import Dataset
from pydicom.uid import UID

from .discover import DEFAULT_LIMITS, FoundFile, Limits
from .quiet import quiet_dicom
from .sequence import MrTiming, classify_mr

#: Reason recorded for DICOM objects that hold no scanner image.
WITHOUT_IMAGE = "DICOM object without a scanner image"
_SECONDARY_CAPTURE = "1.2.840.10008.5.1.4.1.1.7"
#: Reason recorded when the number of frames cannot be true. Nothing is read frame by frame then.
FRAME_COUNT = "DICOM file whose number of frames does not fit its content"
#: The least a frame can take in a file: the header of its item in compressed pixel data.
_MIN_FRAME_BYTES = 8
#: Raw data, registrations, segmentations, surfaces; radiotherapy objects; parametric maps. Some
#: have rows and columns, but none is an image from the scanner.
_NOT_SCANNER_IMAGES = re.compile(r"1\.2\.840\.10008\.5\.1\.4\.1\.1\.(66|481|30)(\..*)?")
_LOSSY_SYNTAXES = frozenset(
    {
        "1.2.840.10008.1.2.4.50",  # JPEG baseline
        "1.2.840.10008.1.2.4.51",  # JPEG extended
        "1.2.840.10008.1.2.4.81",  # JPEG-LS near-lossless
        "1.2.840.10008.1.2.4.91",  # JPEG 2000 (may be lossy; the flag tag settles it, see below)
        "1.2.840.10008.1.2.4.93",
        "1.2.840.10008.1.2.4.203",  # HTJ2K
    }
)
#: Syntaxes that permit both; a file with the lossy tag set to 00 is taken at its word.
_EITHER_SYNTAXES = frozenset(
    {"1.2.840.10008.1.2.4.91", "1.2.840.10008.1.2.4.93", "1.2.840.10008.1.2.4.203"}
)
_REFORMAT_TOKENS = frozenset(
    {
        "REFORMATTED",
        "MPR",
        "MIP",
        "MINIP",
        "MNIP",
        "PROJECTION IMAGE",
        "VRT",
        "SSD",
        "CURVED",
        "RESAMPLED",
    }
)
_LOCALIZER_TOKENS = frozenset({"LOCALIZER", "SCOUT", "TOPOGRAM"})
_LOCALIZER_TEXT = re.compile(
    r"(?<![a-z])(locali[sz]er|scout|survey|surview|topogram|loc|3[ -]?plane)(?![a-z])",
    re.IGNORECASE,
)
_MODALITIES = frozenset({"CT", "MR", "PT", "NM", "US", "CR", "DX", "MG", "XA", "RF", "OT", "SC"})

_TAGS = [
    # identity, reduced to a digest and dropped
    "PatientID", "PatientBirthDate", "IssuerOfPatientID",
    # grouping
    "StudyInstanceUID", "SeriesInstanceUID", "SeriesNumber", "SOPClassUID", "FrameOfReferenceUID", "InstanceNumber",
    # free text, read for the localizer hint only
    "SeriesDescription", "ProtocolName",
    # technical
    "Modality", "ImageType", "BodyPartExamined", "Rows", "Columns", "NumberOfFrames", "SamplesPerPixel",
    "PhotometricInterpretation", "BitsAllocated", "PixelSpacing", "ImagePositionPatient", "ImageOrientationPatient",
    "SliceThickness", "RescaleSlope", "RescaleIntercept", "LossyImageCompression", "ContrastBolusAgent",
    "SharedFunctionalGroupsSequence", "PerFrameFunctionalGroupsSequence",
    # MR contrast and the dimensions that repeat a position
    "ScanningSequence", "SequenceVariant", "EchoTime", "RepetitionTime", "InversionTime", "EchoNumbers",
    "EchoTrainLength", "FlipAngle", "TemporalPositionIdentifier", "DiffusionBValue", "AcquisitionNumber",
    "TriggerTime", "AcquisitionContrast", "InversionRecovery", "EchoPulseSequence", "ComplexImageComponent",
]  # fmt: skip


@dataclass(frozen=True)
class Frame:
    """One 2D image and its place in the patient. Missing geometry stays ``None``."""

    path: Path
    index: int
    rows: int
    cols: int
    position: np.ndarray | None
    row_dir: np.ndarray | None  # direction in which the column index grows
    col_dir: np.ndarray | None  # direction in which the row index grows
    pixel_spacing: tuple[float, float] | None  # (between rows, between columns), as DICOM orders it
    thickness: float | None
    slope: float
    intercept: float
    has_rescale: bool
    stack_id: str | None
    #: Values that may legitimately repeat a position: echo, b-value, phase, image component.
    dimensions: tuple[tuple[str, str], ...]


@dataclass
class ImageObject:
    """One DICOM image file."""

    file: FoundFile
    study_uid: str
    series_uid: str
    frame_of_reference: str
    series_number: int
    identity: str
    modality: str
    multiframe: bool
    secondary_capture: bool
    original: bool  # the image type says ORIGINAL; False also when it says nothing
    derived: bool
    reformat: bool
    localizer: bool
    localizer_hint: bool
    lossy: bool
    transfer_syntax: str
    samples: int
    inverted: bool
    spine: bool | None
    contrast_agent: bool
    sequence: str | None
    timing: MrTiming
    frames: list[Frame] = field(default_factory=list)

    @property
    def group_key(self) -> tuple[Any, ...]:
        """Images that differ in any of these never share a stack."""
        return (
            self.study_uid,
            self.series_uid,
            self.secondary_capture,
            self.localizer,
            self.modality,
        )


def read_image(file: FoundFile, limits: Limits = DEFAULT_LIMITS) -> ImageObject | str:
    """Parse one file. Returns the reason, as text, when it holds no image."""
    try:
        with quiet_dicom():
            ds = pydicom.dcmread(
                file.path, force=True, specific_tags=_TAGS, stop_before_pixels=True
            )
            if _NOT_SCANNER_IMAGES.fullmatch(str(ds.get("SOPClassUID", ""))):
                return WITHOUT_IMAGE
            if not ds.get("Rows") or not ds.get("Columns"):
                return WITHOUT_IMAGE
            if not _frame_count_fits(ds, file, limits):
                return FRAME_COUNT
            return _image_object(ds, file)
    except Exception:  # noqa: BLE001 - a damaged header can raise anything; its text may quote values
        return "unreadable file"


def _frame_count_fits(ds: Dataset, file: FoundFile, limits: Limits) -> bool:
    n = int(ds.get("NumberOfFrames") or 1)
    if n == 1 and "PerFrameFunctionalGroupsSequence" not in ds:
        return True
    if not 1 <= n <= limits.max_frames or n * _MIN_FRAME_BYTES > file.path.stat().st_size:
        return False
    per_frame = ds.get("PerFrameFunctionalGroupsSequence")
    return per_frame is None or len(per_frame) == n


def _image_object(ds: Dataset, file: FoundFile) -> ImageObject:
    sop = str(ds.get("SOPClassUID", ""))
    syntax = str(ds.file_meta.get("TransferSyntaxUID", "")) if hasattr(ds, "file_meta") else ""
    tokens = _image_type_tokens(ds)
    modality = str(ds.get("Modality", "") or "").upper()
    timing = _mr_timing(ds)
    text = f"{ds.get('SeriesDescription', '') or ''} {ds.get('ProtocolName', '') or ''}"
    body = str(ds.get("BodyPartExamined", "") or "").upper().replace(" ", "").replace("_", "")
    identity = "|".join(
        str(ds.get(t, "") or "") for t in ("PatientID", "PatientBirthDate", "IssuerOfPatientID")
    )
    obj = ImageObject(
        file=file,
        study_uid=str(ds.get("StudyInstanceUID", "")),
        series_uid=str(ds.get("SeriesInstanceUID", "")),
        frame_of_reference=str(ds.get("FrameOfReferenceUID", "")),
        series_number=int(ds.get("SeriesNumber") or 0),
        identity=hashlib.sha256(identity.encode()).hexdigest() if identity.strip("|") else "",
        modality=modality if modality in _MODALITIES else "OTHER",
        multiframe="PerFrameFunctionalGroupsSequence" in ds,
        secondary_capture=sop == _SECONDARY_CAPTURE or sop.startswith(_SECONDARY_CAPTURE + "."),
        original="ORIGINAL" in tokens,
        derived=bool(tokens & {"DERIVED", "SECONDARY"}),
        reformat=bool(tokens & _REFORMAT_TOKENS),
        localizer=bool(tokens & _LOCALIZER_TOKENS),
        localizer_hint=bool(_LOCALIZER_TEXT.search(text)),
        lossy=_is_lossy(ds, syntax),
        transfer_syntax=_syntax_name(syntax),
        samples=int(ds.get("SamplesPerPixel") or 1),
        inverted=str(ds.get("PhotometricInterpretation", "")) == "MONOCHROME1",
        spine="SPINE" in body if body else None,
        contrast_agent=bool(ds.get("ContrastBolusAgent")),
        sequence=classify_mr(timing) if modality == "MR" else None,
        timing=timing,
    )
    n = int(ds.get("NumberOfFrames") or 1)
    obj.frames = [_frame(ds, file.path, i) for i in range(n)]
    return obj


def _syntax_name(uid: str) -> str:
    if not uid:
        return "not stated"
    name = UID(uid).name
    return name if name != uid else "private transfer syntax"


def _is_lossy(ds: Dataset, syntax: str) -> bool:
    flag = str(ds.get("LossyImageCompression", "") or "").strip()
    if flag == "01":
        return True
    if syntax in _EITHER_SYNTAXES:
        return flag != "00"
    return syntax in _LOSSY_SYNTAXES


def _image_type_tokens(ds: Dataset) -> set[str]:
    values = ds.get("ImageType") or []
    if isinstance(values, str):
        values = [values]
    tokens = {str(v).strip().upper() for v in values}
    return tokens


def _group(ds: Dataset, name: str, index: int) -> Dataset | None:
    """A functional group macro: the frame's own item first, then the shared one."""
    per_frame = ds.get("PerFrameFunctionalGroupsSequence")
    shared = ds.get("SharedFunctionalGroupsSequence")
    for holder in (
        per_frame[index] if per_frame and index < len(per_frame) else None,
        shared[0] if shared else None,
    ):
        item = holder.get(name) if holder is not None else None
        if item:
            return item[0]
    return None


def _numbers(value: Any, count: int) -> np.ndarray | None:
    if (
        value is None
        or isinstance(value, str)
        or not hasattr(value, "__len__")
        or len(value) != count
    ):
        return None
    out = np.array([float(v) for v in value], dtype=np.float64)
    return out if np.all(np.isfinite(out)) else None


def _float(value: Any) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if np.isfinite(out) else None


def _frame(ds: Dataset, path: Path, index: int) -> Frame:
    empty = Dataset()
    multiframe = "PerFrameFunctionalGroupsSequence" in ds
    n = int(ds.get("NumberOfFrames") or 1)

    def macro(name: str) -> Dataset:
        if multiframe:
            return _group(ds, name, index) or empty
        # One position tag cannot place several frames: a plain multi-frame object has no geometry.
        return ds if n == 1 else empty

    position = _numbers(macro("PlanePositionSequence").get("ImagePositionPatient"), 3)
    orientation = _numbers(macro("PlaneOrientationSequence").get("ImageOrientationPatient"), 6)
    measures = macro("PixelMeasuresSequence")
    spacing = _numbers(measures.get("PixelSpacing"), 2)
    transform = macro("PixelValueTransformationSequence") if multiframe else ds
    slope, intercept = (
        _float(transform.get("RescaleSlope")),
        _float(transform.get("RescaleIntercept")),
    )
    content = _group(ds, "FrameContentSequence", index) if multiframe else None
    stack_id = content.get("StackID") if content is not None else None
    return Frame(
        path=path,
        index=index,
        rows=int(ds.Rows),
        cols=int(ds.Columns),
        position=position,
        row_dir=None if orientation is None else orientation[:3],
        col_dir=None if orientation is None else orientation[3:],
        pixel_spacing=None
        if spacing is None or np.any(spacing <= 0)
        else (float(spacing[0]), float(spacing[1])),
        thickness=_float(measures.get("SliceThickness")),
        slope=1.0 if slope is None or slope == 0 else slope,
        intercept=0.0 if intercept is None else intercept,
        has_rescale=slope is not None and slope != 0 and intercept is not None,
        stack_id=None if stack_id is None else str(stack_id),
        dimensions=_dimensions(ds, index) if multiframe else _classic_dimensions(ds),
    )


def _classic_dimensions(ds: Dataset) -> tuple[tuple[str, str], ...]:
    names = (
        "EchoNumbers", "EchoTime", "DiffusionBValue", "TemporalPositionIdentifier",
        "ImageType", "InversionTime", "TriggerTime", "AcquisitionNumber",
    )  # fmt: skip
    return tuple((name, str(ds.get(name))) for name in names if ds.get(name) is not None)


def _dimensions(ds: Dataset, index: int) -> tuple[tuple[str, str], ...]:
    out: list[tuple[str, str]] = []
    wanted = (
        ("MREchoSequence", "EffectiveEchoTime"),
        ("MRDiffusionSequence", "DiffusionBValue"),
        ("MRImageFrameTypeSequence", "ComplexImageComponent"),
        ("MRImageFrameTypeSequence", "FrameType"),
        ("CTImageFrameTypeSequence", "FrameType"),
        ("FrameContentSequence", "TemporalPositionIndex"),
        ("FrameContentSequence", "FrameAcquisitionNumber"),
    )
    for sequence, name in wanted:
        item = _group(ds, sequence, index)
        value = item.get(name) if item is not None else None
        if value is not None:
            out.append((name, str(value)))
    return tuple(out)


def _mr_timing(ds: Dataset) -> MrTiming:
    def pick(sequence: str, name: str) -> Any:
        item = _group(ds, sequence, 0)
        value = item.get(name) if item is not None else None
        return ds.get(name) if value is None else value

    inversion = pick("MRModifierSequence", "InversionTimes")
    if inversion is None:
        inversion = ds.get("InversionTime")
    if (
        inversion is not None
        and not isinstance(inversion, (int, float, str))
        and hasattr(inversion, "__len__")
    ):
        inversion = inversion[0] if len(inversion) else None
    recovery = pick("MRModifierSequence", "InversionRecovery")
    scanning = ds.get("ScanningSequence") or []
    scanning = [scanning] if isinstance(scanning, str) else list(scanning)
    echo = pick("MREchoSequence", "EffectiveEchoTime")
    n_frames = int(ds.get("NumberOfFrames") or 1)
    b_values = [
        _float(item.get("DiffusionBValue"))
        for i in range(n_frames)
        if (item := _group(ds, "MRDiffusionSequence", i)) is not None
    ]
    b_values.append(_float(ds.get("DiffusionBValue")))
    return MrTiming(
        echo_time_ms=_float(echo if echo is not None else ds.get("EchoTime")),
        repetition_time_ms=_float(pick("MRTimingAndRelatedParametersSequence", "RepetitionTime")),
        inversion_time_ms=_float(inversion),
        inversion_recovery=str(recovery).upper() == "YES" or "IR" in scanning,
        gradient_echo="GR" in scanning
        or str(ds.get("EchoPulseSequence", "")).upper() == "GRADIENT",
        spin_echo="SE" in scanning or str(ds.get("EchoPulseSequence", "")).upper() == "SPIN",
        stated_contrast=str(pick("MRImageFrameTypeSequence", "AcquisitionContrast") or "").upper(),
        max_b_value=max((b for b in b_values if b is not None), default=None),
    )
