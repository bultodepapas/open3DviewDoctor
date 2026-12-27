"""Stage 1: an input folder, ZIP or file becomes volumes on disk and one technical record."""

from __future__ import annotations

import tempfile
from collections.abc import Iterable
from importlib.metadata import version
from pathlib import Path

import numpy as np

from .. import __version__
from ..core.coords import PATIENT_LEFT, PATIENT_POSTERIOR, PATIENT_SUPERIOR
from ..core.gates import GateResult, Outcome
from ..core.hashing import sha256_bytes, write_sidecar
from ..core.structures import Tier
from ..core.volume import Volume, save_nifti
from .discover import DEFAULT_LIMITS, FoundFile, Limits, discover
from .errors import IngestError
from .frames import ImageObject, read_image
from .geometry import (
    check_stack,
    hard,
    out_of_memory,
    result,
    slice_thickness,
    stopped,
    tier_cap,
)
from .nifti import read_nifti
from .pixels import DecodeError, NeedsMoreMemory, RescaleFacts, load_volume
from .records import Orientation, SeriesRecord, StackRecord, StudyRecord
from .second_reader import cross_check
from .stacks import Series, Stack, axis_angle_deg, group_series

RECORD_NAME = "study.json"
#: A normal within this angle of a body axis takes that plane's name. Angled spine slices reach
#: 20 to 30 degrees and are still called axial.
_PLANE_DEG = 35.0


def ingest_study(
    source: str | Path,
    out_dir: str | Path,
    *,
    limits: Limits = DEFAULT_LIMITS,
    second_reader: bool = True,
) -> StudyRecord:
    """Read a study, run gate 1 on every stack, and write the volumes that passed.

    ``out_dir`` receives ``study.json`` and ``volumes/<stack_id>.nii.gz``, each with its hash next
    to it. A stack that fails a hard check gets ``usable=False``, its reasons, and no volume file.
    Images of more than one person stop the whole study: the record then lists no series.
    Raises :class:`IngestError` when the input as a whole is refused.
    """
    out_dir = Path(out_dir)
    (out_dir / "volumes").mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="trasluz-ingest-") as tmp:
        found = discover(source, tmp, limits)
        images: list[ImageObject] = []
        for f in (f for f in found.files if f.kind == "dicom"):
            image = read_image(f, limits)
            if isinstance(image, str):
                found.skip(image)
            else:
                images.append(image)
        nifti = sorted((f for f in found.files if f.kind == "nifti"), key=lambda f: f.sha256)
        if not images and not nifti:
            raise IngestError("no readable medical image was found in the input")

        study_gates = [_one_person(images)]
        studies = _numbering(i.study_uid for i in images)
        frames_of_reference = _numbering(
            i.frame_of_reference for i in images if i.frame_of_reference
        )
        series: list[SeriesRecord] = []
        if stopped(study_gates):
            images, nifti = [], []
        for group in group_series(images):
            record = _series_record(group, f"s{len(series) + 1:02d}", studies, frames_of_reference)
            split = _split_result(group)
            for n, stack in enumerate(group.stacks, start=1):
                stack_id = f"{record.series_id}-{n}"
                stack_record, volume = _process_stack(stack, stack_id, group, limits, second_reader)
                stack_record.gates.insert(0, split)
                _store(stack_record, volume, out_dir)
                record.stacks.append(stack_record)
            series.append(record)
        for f in nifti:
            series.append(
                _nifti_series(f, f"s{len(series) + 1:02d}", out_dir, limits, len(studies) + 1)
            )

    study = StudyRecord(
        pipeline_version=__version__,
        readers={
            name: version(name) for name in ("pydicom", "python-gdcm", "SimpleITK", "nibabel")
        },
        n_files_seen=found.n_files_seen,
        skipped=dict(sorted(found.skipped.items())),
        study_gates=study_gates,
        series=series,
    )
    study.save(out_dir / RECORD_NAME)
    write_sidecar(out_dir / RECORD_NAME)
    return study


def _numbering(values: Iterable[str]) -> dict[str, int]:
    """Identifiers become 1, 2, 3 in a stable order, so that none is written out."""
    return {v: n for n, v in enumerate(sorted(set(values)), start=1)}


def _one_person(images: list[ImageObject]) -> GateResult:
    n = len({i.identity for i in images if i.identity})
    return hard(
        "one_person",
        n <= 1,
        "Nothing in the input suggests more than one person.",
        "The input holds images registered under more than one identity; give one person's study at a time.",
        n_identities=n,
    )


#: How the tags that separate volumes at one place are said.
_REPEATED_BY = {
    "DiffusionBValue": "diffusion weighting",
    "EchoNumbers": "echo",
    "EchoTime": "echo",
    "EffectiveEchoTime": "echo",
    "TemporalPositionIdentifier": "time",
    "TemporalPositionIndex": "time",
    "TriggerTime": "phase of the heartbeat",
    "NominalCardiacTriggerDelayTime": "phase of the heartbeat",
    "ComplexImageComponent": "image component",
    "ImageType": "image type",
    "FrameType": "image type",
    "InversionTime": "inversion time",
}


def _split_result(series: Series) -> GateResult:
    n = len(series.stacks)
    if n == 1:
        return result(
            "series_is_one_stack", "soft", Outcome.PASS, "The series forms one stack.", n_stacks=1
        )
    if series.repeated_by:
        by = list(dict.fromkeys(_REPEATED_BY.get(t, "acquisition") for t in series.repeated_by))
        return result(
            "series_is_one_stack",
            "soft",
            Outcome.WARN,
            f"The series holds several volumes that differ in {' and '.join(by)}; "
            f"it was split into {n} stacks, and each was read on its own.",
            n_stacks=n,
            differ_in=by,
        )
    return result(
        "series_is_one_stack",
        "soft",
        Outcome.WARN,
        f"The series holds {n} groups of slices that cannot form one volume; each was read on its own.",
        n_stacks=n,
    )


def _process_stack(
    stack: Stack, stack_id: str, series: Series, limits: Limits, second_reader: bool
) -> tuple[StackRecord, Volume | None]:
    gates = check_stack(stack, limits, second_reader=second_reader)
    volume: Volume | None = None
    facts: RescaleFacts | None = None
    if not stopped(gates):
        try:
            volume, facts = load_volume(stack, limits)
        except NeedsMoreMemory as e:
            gates = [g for g in gates if g.check != "volume_size_within_limit"]
            gates.append(out_of_memory(e.needed, e.allowed))
        except DecodeError as e:
            gates.append(_not_decoded(stack, str(e)))
    if volume is not None and facts is not None:
        gates.append(hard("pixels_decoded", True, "The pixel data was decoded.", ""))
        gates += _value_checks(volume, facts, series.images[0].modality)
        if second_reader and not stopped(gates):
            gates += cross_check(stack, volume, series_was_split=len(series.stacks) > 1)
    usable = volume is not None and not stopped(gates)
    record = StackRecord(
        stack_id=stack_id,
        usable=usable,
        n_slices=len(stack.frames),
        slice_thickness_mm=slice_thickness(stack),
        scale_confirmed=all(f.pixel_spacing for f in stack.frames),
        tier_cap=_cap(gates),
        gates=gates,
    )
    if stack.has_geometry:
        record.orientation, record.angle_to_plane_deg = orientation_class(stack.normal)
    if volume is not None and facts is not None:
        _describe_grid(record, volume, slice_axis=2)
        record.value_units = (
            "HU" if _is_hounsfield(series.images[0].modality, facts) else "arbitrary"
        )
        record.values_note = _values_note(facts)
    return record, volume if usable else None


def _not_decoded(stack: Stack, error: str) -> GateResult:
    """Say what was tried. Whether the file or the decoder is at fault is for a person to find out."""
    syntaxes = sorted({i.transfer_syntax for i in stack.images})
    bits = max(
        (high - low + 1).bit_length() - 1 for low, high in (f.stored_range for f in stack.frames)
    )
    compressed = [s for s in syntaxes if "Endian" not in s and s != "not stated"]
    message = "The pixel data could not be decoded."
    if compressed:
        message = (
            f"The pixel data could not be decoded. It is compressed as {', '.join(compressed)} with "
            f"{bits} bits per pixel, and the decoders used here did not read it: either this form is "
            "not supported or the files are damaged. An export without compression would tell."
        )
    return hard(
        "pixels_decoded",
        False,
        "",
        message,
        error=error,
        transfer_syntax=syntaxes,
        bits_stored=bits,
    )


def _cap(gates: list[GateResult]) -> Tier | None:
    cap = tier_cap(gates)
    return Tier(cap) if cap else None


def _is_hounsfield(modality: str, facts: RescaleFacts) -> bool:
    return modality == "CT" and facts.missing_in == 0


def _value_checks(volume: Volume, facts: RescaleFacts, modality: str) -> list[GateResult]:
    finite = hard(
        "values_finite",
        _all_finite(volume.data),
        "Every voxel has a value.",
        "Some voxels hold no number.",
    )
    if stopped([finite]):
        return [finite]
    low, high = float(volume.data.min()), float(volume.data.max())
    out = [
        finite,
        hard(
            "pixels_not_blank",
            high > low,
            "The images hold more than one value.",
            "Every voxel has the same value.",
            lowest=round(low, 4),
            highest=round(high, 4),
        ),
    ]
    if modality == "CT" and facts.missing_in:
        out.append(
            result(
                "ct_rescale_present",
                "soft",
                Outcome.WARN,
                "The conversion to Hounsfield units is missing, so the values are not in Hounsfield units.",
                n_slices_without=facts.missing_in,
            )
        )
    return out


def _all_finite(data: np.ndarray) -> bool:
    """Slice by slice, and not at all for whole numbers, which cannot be anything else."""
    if np.issubdtype(data.dtype, np.integer):
        return True
    return all(bool(np.isfinite(data[:, :, k]).all()) for k in range(data.shape[2]))


def _values_note(facts: RescaleFacts) -> str:
    if not facts.applied:
        return "stored values, no rescale needed"
    how = "slice by slice" if facts.varies_between_slices else "the same for every slice"
    return f"standard rescale slope and intercept applied, {how}; no vendor scaling"


def orientation_class(normal: np.ndarray) -> tuple[Orientation, float]:
    """The plane whose axis is closest to the slice normal, and the angle to it in degrees."""
    axes: dict[Orientation, np.ndarray] = {
        "sagittal": PATIENT_LEFT,
        "coronal": PATIENT_POSTERIOR,
        "axial": PATIENT_SUPERIOR,
    }
    angles = {
        name: axis_angle_deg(normal * np.sign(normal @ axis or 1.0), axis)
        for name, axis in axes.items()
    }
    name = min(angles, key=angles.__getitem__)
    angle = round(angles[name], 3)
    return (name if angle <= _PLANE_DEG else "oblique"), angle


def _describe_grid(record: StackRecord, volume: Volume, slice_axis: int | None) -> None:
    record.shape = volume.shape
    record.voxel_size_mm = tuple(round(s, 6) for s in volume.spacing)  # type: ignore[assignment]
    record.largest_voxel_side_mm = max(record.voxel_size_mm)  # type: ignore[type-var]
    record.slice_axis = slice_axis
    record.slice_spacing_mm = None if slice_axis is None else record.voxel_size_mm[slice_axis]
    record.affine_lps = [[float(x) for x in row] for row in volume.affine]


def _store(record: StackRecord, volume: Volume | None, out_dir: Path) -> None:
    if volume is None:
        return
    path = out_dir / "volumes" / f"{record.stack_id}.nii.gz"
    save_nifti(volume, path)
    record.volume_file = f"volumes/{path.name}"
    record.volume_sha256 = write_sidecar(path)


def _series_record(
    series: Series, series_id: str, studies: dict[str, int], frames_of_reference: dict[str, int]
) -> SeriesRecord:
    images = series.images
    first = images[0]
    ct, mr = first.modality == "CT", first.modality == "MR"
    sequences = {i.sequence for i in images}
    syntaxes = {i.transfer_syntax for i in images}
    return SeriesRecord(
        series_id=series_id,
        source="dicom",
        modality=first.modality,
        n_files=len(images),
        n_frames=sum(len(i.frames) for i in images),
        encoding="multi-frame" if any(i.multiframe for i in images) else "classic",
        transfer_syntax=syntaxes.pop() if len(syntaxes) == 1 else "mixed",
        sha256=_joint_hash(i.file.sha256 for i in images),
        study_index=studies[first.study_uid],
        frame_of_reference_index=frames_of_reference.get(first.frame_of_reference),
        sequence=_series_sequence(sequences),
        kernel="unknown" if ct else None,
        contrast_phase="unknown" if ct else None,
        contrast_agent=any(i.contrast_agent for i in images),
        echo_time_ms=first.timing.echo_time_ms if mr else None,
        repetition_time_ms=first.timing.repetition_time_ms if mr else None,
        inversion_time_ms=first.timing.inversion_time_ms if mr else None,
        spine=first.spine,
        body_part=first.body_part,
        localizer=any(i.localizer or i.localizer_hint for i in images),
        reformat=any(i.reformat for i in images)
        or all(f.computed for i in images for f in i.frames),
        secondary_capture=any(i.secondary_capture for i in images),
    )


def _series_sequence(found: set[str | None]) -> str | None:
    """One class for the series. Images with b = 0 belong to the diffusion series they came with."""
    if "DWI" in found:
        return "DWI"
    return next(iter(found)) if len(found) == 1 else None


def _joint_hash(hashes: Iterable[str]) -> str:
    return sha256_bytes("\n".join(sorted(hashes)).encode("ascii"))


def _nifti_series(
    file: FoundFile, series_id: str, out_dir: Path, limits: Limits, study_index: int
) -> SeriesRecord:
    volume, gates, scale_confirmed = read_nifti(file.path, limits)
    stack = StackRecord(
        stack_id=f"{series_id}-1",
        usable=volume is not None,
        n_slices=0,
        scale_confirmed=scale_confirmed,
        tier_cap=_cap(gates),
        values_note="values as stored in the NIfTI file; their unit is not stated",
        gates=gates,
    )
    if volume is not None:
        # The file does not say which axis the slices were stacked along; the coarsest one is a
        # safe reading only when it is clearly coarser than the other two.
        spacing = np.array(volume.spacing)
        coarse = int(np.argmax(spacing))
        clear = spacing[coarse] > 1.2 * np.sort(spacing)[1]
        _describe_grid(stack, volume, coarse if clear else None)
        stack.n_slices = volume.shape[coarse]
        if clear:
            stack.orientation, stack.angle_to_plane_deg = orientation_class(
                volume.direction[:, coarse]
            )
        _store(stack, volume, out_dir)
    return SeriesRecord(
        series_id=series_id,
        source="nifti",
        modality="OTHER",
        n_files=1,
        n_frames=stack.n_slices,
        encoding="nifti",
        sha256=_joint_hash([file.sha256]),
        study_index=study_index,
        stacks=[stack],
    )
