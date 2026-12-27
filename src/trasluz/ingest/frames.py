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
from pydicom.uid import (
    UID,
    EnhancedCTImageStorage,
    EnhancedMRColorImageStorage,
    EnhancedMRImageStorage,
    EnhancedPETImageStorage,
    LegacyConvertedEnhancedCTImageStorage,
    LegacyConvertedEnhancedMRImageStorage,
    LegacyConvertedEnhancedPETImageStorage,
)

from . import image_kind as kind
from .about import _PART_OF, _letters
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
#: Classes made for many frames. Such a file keeps its geometry in functional groups even when it
#: holds one frame. Every other class is a plain image unless it states more than one frame: some
#: scanners add a functional groups sequence to plain images, for coil or diffusion data only.
_MULTI_FRAME_CLASSES = frozenset(
    {
        EnhancedCTImageStorage,
        EnhancedMRImageStorage,
        EnhancedMRColorImageStorage,
        EnhancedPETImageStorage,
        LegacyConvertedEnhancedCTImageStorage,
        LegacyConvertedEnhancedMRImageStorage,
        LegacyConvertedEnhancedPETImageStorage,
    }
)
#: Private b-values, as (creator, creator's element, value's element). Used only when the standard
#: tag is absent and the creator matches. GE adds 1e9 to mark a value it has scaled.
_PRIVATE_B_VALUES = (
    ("SIEMENS MR HEADER", 0x00190010, 0x0019100C),
    ("GEMS_PARM_01", 0x00430010, 0x00431039),
    ("Philips Imaging DD 001", 0x20010010, 0x20011003),
)
_GE_SCALED = 1_000_000_000
#: Siemens names its diffusion sequences after the b-value: ``*ep_b1000#17``.
_B_IN_NAME = re.compile(r"ep_b(\d+)(?![\d_])")
#: Two statements of the same geometry agree within the rounding of a decimal string.
_SAME_MM = 1e-2
_SAME_COSINE = 1e-3
_SAME_SPACING = 1e-4
_MODALITIES = frozenset({"CT", "MR", "PT", "NM", "US", "CR", "DX", "MG", "XA", "RF", "OT", "SC"})

_TAGS = [
    # identity, reduced to a digest and dropped
    "PatientID", "PatientBirthDate", "IssuerOfPatientID",
    # grouping
    "StudyInstanceUID", "SeriesInstanceUID", "SeriesNumber", "SOPClassUID", "FrameOfReferenceUID", "InstanceNumber",
    # free text, read only for a hint that an image is a planning view or computed from others
    "SeriesDescription", "ProtocolName", "DerivationDescription",
    # technical
    "Modality", "ImageType", "BodyPartExamined", "Rows", "Columns", "NumberOfFrames", "SamplesPerPixel",
    "PhotometricInterpretation", "BitsAllocated", "BitsStored", "PixelRepresentation", "PixelSpacing", "ImagePositionPatient", "ImageOrientationPatient",
    "SliceThickness", "RescaleSlope", "RescaleIntercept", "LossyImageCompression", "ContrastBolusAgent",
    "SharedFunctionalGroupsSequence", "PerFrameFunctionalGroupsSequence",
    "ScanOptions", "VolumeBasedCalculationTechnique", "DerivationCodeSequence",
    # MR contrast and the dimensions that repeat a position
    "ScanningSequence", "SequenceVariant", "EchoTime", "RepetitionTime", "InversionTime", "EchoNumbers",
    "EchoTrainLength", "FlipAngle", "TemporalPositionIdentifier", "DiffusionBValue", "AcquisitionNumber",
    "TriggerTime", "AcquisitionContrast", "InversionRecovery", "EchoPulseSequence", "ComplexImageComponent",
    "SequenceName", "EchoPlanarPulseSequence",
    *(tag for _, creator, value in _PRIVATE_B_VALUES for tag in (creator, value)),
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
    #: The file states this frame's geometry or rescale twice, with different values.
    contradictory: bool = False
    #: Smallest and largest value the stored pixels can take, by their number of bits.
    stored_range: tuple[int, int] = (-32768, 32767)
    #: This frame's own type says that it was computed from others.
    computed: bool = False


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
    reformat: bool  # computed from other images: a projection, a reformat, a rendering or a map
    reformat_hint: bool  # only the free text says so
    map_hint: bool  # marked as original and as a map at once
    localizer: bool
    localizer_hint: bool
    fluoroscopy: bool
    mosaic: bool
    lossy: bool
    transfer_syntax: str
    samples: int
    inverted: bool
    spine: bool | None
    body_part: str | None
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
            self.reformat,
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
    image_type = _values(ds, "ImageType")
    tokens = set(image_type)
    options = _values(ds, "ScanOptions")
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
        multiframe=_is_multiframe(ds),
        secondary_capture=sop == _SECONDARY_CAPTURE or sop.startswith(_SECONDARY_CAPTURE + "."),
        original="ORIGINAL" in tokens,
        derived=bool(tokens & {"DERIVED", "SECONDARY"}),
        reformat=_is_computed(ds, image_type),
        reformat_hint=kind.described_as_computed(
            f"{text} {ds.get('DerivationDescription', '') or ''}", modality
        ),
        map_hint=kind.original_and_map(image_type),
        localizer=kind.is_localizer(image_type, options),
        localizer_hint=kind.described_as_localizer(text),
        fluoroscopy=modality == "CT" and kind.is_fluoroscopy(image_type, options),
        mosaic=kind.is_mosaic(image_type),
        lossy=_is_lossy(ds, syntax),
        transfer_syntax=_syntax_name(syntax),
        samples=int(ds.get("SamplesPerPixel") or 1),
        inverted=str(ds.get("PhotometricInterpretation", "")) == "MONOCHROME1",
        spine="SPINE" in body if body else None,
        body_part=_PART_OF.get(_letters(body)),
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


def _values(ds: Dataset, name: str) -> list[str]:
    """The values of a coded tag, in order, in upper case."""
    values = ds.get(name) or []
    if isinstance(values, str):
        values = [values]
    return [str(v).strip().upper() for v in values]


def _is_multiframe(ds: Dataset) -> bool:
    return int(ds.get("NumberOfFrames") or 1) > 1 or ds.get("SOPClassUID") in _MULTI_FRAME_CLASSES


def _is_computed(ds: Dataset, image_type: list[str]) -> bool:
    codes = [str(item.get("CodeValue", "")) for item in ds.get("DerivationCodeSequence") or []]
    technique = str(ds.get("VolumeBasedCalculationTechnique", "") or "")
    return kind.is_computed(image_type, [technique], codes)


def _holders(ds: Dataset, index: int) -> list[Dataset]:
    """Where a functional group of a frame may be: in the frame's own item, or in the shared one."""
    per_frame = ds.get("PerFrameFunctionalGroupsSequence")
    shared = ds.get("SharedFunctionalGroupsSequence")
    return [
        *([per_frame[index]] if per_frame and index < len(per_frame) else []),
        *([shared[0]] if shared else []),
    ]


def _group(ds: Dataset, name: str, index: int) -> Dataset | None:
    """A functional group macro: the frame's own item first, then the shared one."""
    for holder in _holders(ds, index):
        if item := holder.get(name):
            return item[0]
    return None


def _stated(ds: Dataset, group: str, name: str, index: int, *, top_level: bool) -> list[Any]:
    """Every value the file gives for one attribute of one frame."""
    found = [item[0].get(name) for h in _holders(ds, index) if (item := h.get(group))]
    if top_level:
        found.append(ds.get(name))
    return [v for v in found if v not in (None, "")]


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


def _vectors(values: list[Any], count: int) -> list[np.ndarray]:
    return [v for v in (_numbers(value, count) for value in values) if v is not None]


def _differ(values: list[np.ndarray] | list[float], tolerance: float, relative: float = 0) -> bool:
    return any(not np.allclose(v, values[0], rtol=relative, atol=tolerance) for v in values[1:])


def _stored_range(ds: Dataset) -> tuple[int, int]:
    bits = int(ds.get("BitsStored") or ds.get("BitsAllocated") or 16)
    if int(ds.get("PixelRepresentation") or 0):
        return -(1 << (bits - 1)), (1 << (bits - 1)) - 1
    return 0, (1 << bits) - 1


def _frame(ds: Dataset, path: Path, index: int) -> Frame:
    """The geometry of one frame may stand in its functional groups or at the top of the file.

    Both are read, whatever the class of the file. When both state a value they must agree: a file
    that contradicts itself is marked, and gate 1 stops it instead of choosing.
    """
    # One position at the top cannot place several frames: a file with many frames and no
    # functional groups has no geometry.
    single = int(ds.get("NumberOfFrames") or 1) == 1

    def stated(group: str, name: str, top_level: bool = single) -> list[Any]:
        return _stated(ds, group, name, index, top_level=top_level)

    positions = _vectors(stated("PlanePositionSequence", "ImagePositionPatient"), 3)
    orientations = _vectors(stated("PlaneOrientationSequence", "ImageOrientationPatient"), 6)
    spacings = _vectors(stated("PixelMeasuresSequence", "PixelSpacing"), 2)
    thickness = stated("PixelMeasuresSequence", "SliceThickness")
    # A rescale at the top holds for every frame of a file without functional groups.
    whole_file = single or not _holders(ds, index)
    transform = "PixelValueTransformationSequence"
    slopes, intercepts = (
        [x for v in stated(transform, name, whole_file) if (x := _float(v)) is not None]
        for name in ("RescaleSlope", "RescaleIntercept")
    )
    # The size of a pixel is the same for the whole file, so the top may not contradict it either.
    all_spacings = _vectors(stated("PixelMeasuresSequence", "PixelSpacing", True), 2)
    position = positions[0] if positions else None
    orientation = orientations[0] if orientations else None
    spacing = spacings[0] if spacings else None
    slope = slopes[0] if slopes else None
    intercept = intercepts[0] if intercepts else None
    content = _group(ds, "FrameContentSequence", index)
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
        thickness=_float(thickness[0]) if thickness else None,
        slope=1.0 if slope is None or slope == 0 else slope,
        intercept=0.0 if intercept is None else intercept,
        has_rescale=slope is not None and slope != 0 and intercept is not None,
        stack_id=None if stack_id is None else str(stack_id),
        dimensions=_dimensions(ds, index),
        contradictory=_differ(positions, _SAME_MM)
        or _differ(orientations, _SAME_COSINE)
        or _differ(all_spacings, _SAME_SPACING)
        or _differ(slopes, 0.0, 1e-6)
        or _differ(intercepts, 0.0, 1e-6),
        stored_range=_stored_range(ds),
        computed=_frame_is_computed(ds, index),
    )


def _frame_is_computed(ds: Dataset, index: int) -> bool:
    for name in ("MRImageFrameTypeSequence", "CTImageFrameTypeSequence"):
        if (item := _group(ds, name, index)) is not None:
            return _is_computed(item, _values(item, "FrameType"))
    return False


def _dimensions(ds: Dataset, index: int) -> tuple[tuple[str, str], ...]:
    b_value = _b_value(ds, index)
    return (
        *(() if b_value is None else (("DiffusionBValue", f"{b_value:g}"),)),
        *_group_dimensions(ds, index),
        *(_classic_dimensions(ds) if int(ds.get("NumberOfFrames") or 1) == 1 else ()),
    )


def _b_value(ds: Dataset, index: int) -> float | None:
    """The b-value of a frame: the standard tag, a known private one, or the sequence's name."""
    item = _group(ds, "MRDiffusionSequence", index)
    for holder in (item, ds):
        value = _float(holder.get("DiffusionBValue")) if holder is not None else None
        if value is not None:
            return value
    for creator, creator_tag, value_tag in _PRIVATE_B_VALUES:
        if creator_tag not in ds or str(ds[creator_tag].value).strip() != creator:
            continue
        value = ds[value_tag].value if value_tag in ds else None
        if isinstance(value, bytes):
            continue  # an implicit file whose private tag has no known type
        if hasattr(value, "__len__") and not isinstance(value, str):
            value = value[0] if len(value) else None
        number = _float(value)
        if number is not None:
            return number % _GE_SCALED if number >= _GE_SCALED else number
    found = _B_IN_NAME.search(str(ds.get("SequenceName", "") or ""))
    return float(found.group(1)) if found else None


def _classic_dimensions(ds: Dataset) -> tuple[tuple[str, str], ...]:
    names = (
        "EchoNumbers", "EchoTime", "TemporalPositionIdentifier",
        "ImageType", "InversionTime", "TriggerTime", "AcquisitionNumber",
    )  # fmt: skip
    return tuple((name, str(ds.get(name))) for name in names if ds.get(name) is not None)


def _group_dimensions(ds: Dataset, index: int) -> tuple[tuple[str, str], ...]:
    out: list[tuple[str, str]] = []
    wanted = (
        ("MREchoSequence", "EffectiveEchoTime"),
        ("MRImageFrameTypeSequence", "ComplexImageComponent"),
        ("MRImageFrameTypeSequence", "FrameType"),
        ("CTImageFrameTypeSequence", "FrameType"),
        ("FrameContentSequence", "TemporalPositionIndex"),
        ("CardiacSynchronizationSequence", "NominalCardiacTriggerDelayTime"),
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
    b_values = [b for i in range(n_frames) if (b := _b_value(ds, i)) is not None]
    name = str(ds.get("SequenceName", "") or "")
    planar = str(ds.get("EchoPlanarPulseSequence", "") or "").upper()
    return MrTiming(
        echo_time_ms=_float(echo if echo is not None else ds.get("EchoTime")),
        repetition_time_ms=_float(pick("MRTimingAndRelatedParametersSequence", "RepetitionTime")),
        inversion_time_ms=_float(inversion),
        inversion_recovery=str(recovery).upper() == "YES" or "IR" in scanning,
        gradient_echo="GR" in scanning
        or str(ds.get("EchoPulseSequence", "")).upper() == "GRADIENT",
        spin_echo="SE" in scanning or str(ds.get("EchoPulseSequence", "")).upper() == "SPIN",
        stated_contrast=str(pick("MRImageFrameTypeSequence", "AcquisitionContrast") or "").upper(),
        max_b_value=max(b_values, default=None),
        diffusion=kind.shows_diffusion(_values(ds, "ImageType")) or bool(_B_IN_NAME.search(name)),
        echo_planar="EP" in scanning or planar == "YES",
    )
