"""Read a NIfTI input and run the gate 1 checks that still apply."""

from __future__ import annotations

import math
import os
import tempfile
from pathlib import Path

import nibabel as nib
import numpy as np

from ..core.gates import GateResult, Outcome
from ..core.volume import Volume, holds_one_volume, load_nifti
from . import tolerances as tol
from .discover import DEFAULT_LIMITS, Limits, check_expansion
from .geometry import hard, out_of_memory, result, stopped
from .memory import bytes_allowed

_NO_FACTS = (
    "A NIfTI file does not carry the scanner's facts: modality, slice thickness, compression, gaps."
)


def read_nifti(
    source: Path, limits: Limits = DEFAULT_LIMITS
) -> tuple[Volume | None, list[GateResult], bool]:
    """The volume (None if a hard check failed), the checks, and whether the scale is confirmed."""
    with open(source, "rb") as f:
        packed = f.read(2) == b"\x1f\x8b"
    with tempfile.TemporaryDirectory(prefix="trasluz-") as tmp:
        # nibabel goes by the extension; ingest goes by content, so the file gets a fitting name.
        path = Path(tmp, "volume.nii.gz" if packed else "volume.nii")
        os.symlink(source.resolve(), path)
        return _read_named(path, limits)


def _read_named(path: Path, limits: Limits) -> tuple[Volume | None, list[GateResult], bool]:
    try:
        header = nib.load(str(path))
    except Exception:  # noqa: BLE001 - nibabel raises many types; its text may quote the file name
        return None, [hard("nifti_readable", False, "", "The NIfTI file cannot be read.")], False
    one_volume = hard(
        "one_volume",
        holds_one_volume(header.shape) and math.prod(header.shape) <= limits.max_voxels,
        "The file holds one 3D volume.",
        "The file does not hold one 3D volume within the size limit.",
        shape=[int(n) for n in header.shape],
    )
    if stopped([one_volume]):
        return None, [one_volume], False
    if path.name.endswith(".gz"):
        # Before any voxel is unpacked: the header says how much there is to unpack.
        declared = math.prod(header.shape) * header.get_data_dtype().itemsize
        check_expansion(declared, path.stat().st_size, limits)
    needed, allowed = _bytes_needed(header), bytes_allowed(limits)
    if allowed is not None and needed > allowed:
        return None, [one_volume, out_of_memory(needed, allowed)], False
    millimetres = header.header.get_xyzt_units()[0] == "mm"
    gates = [
        # Thin voxels in the file may be resampled from thick slices, and nothing here tells.
        result("dicom_facts_available", "soft", Outcome.NOT_RUN, _NO_FACTS, caps_tier="B"),
        one_volume,
        _placement(header),
        result(
            "scale_unit_stated",
            "soft",
            Outcome.PASS if millimetres else Outcome.WARN,
            "The file states its unit as millimetres."
            if millimetres
            else "The file does not state millimetres as its unit, so the scale is not confirmed.",
            **({} if millimetres else {"caps_tier": "B"}),
        ),
    ]
    if stopped(gates):
        return None, gates, millimetres
    try:
        volume = load_nifti(path)
    except ValueError:
        gates.append(
            hard("affine_valid", False, "", "The position matrix of the file is not usable.")
        )
        return None, gates, millimetres
    except Exception:  # noqa: BLE001
        gates.append(
            hard("nifti_readable", False, "", "The voxel values of the file cannot be read.")
        )
        return None, gates, millimetres
    gates += _grid(volume)
    return (None if stopped(gates) else volume), gates, millimetres


def _bytes_needed(header) -> int:
    """The values as read, a second copy in another memory order, and one byte for a check."""
    scaled = (header.dataobj.slope, header.dataobj.inter) != (1.0, 0.0)
    size = max(8, header.get_data_dtype().itemsize) if scaled else header.get_data_dtype().itemsize
    return math.prod(header.shape) * (2 * size + 1)


def _placement(header) -> GateResult:
    """Both NIfTI transforms may be present. If they disagree, no rule says which one is right."""
    sform, s_code = header.get_sform(coded=True)
    qform, q_code = header.get_qform(coded=True)
    check = "position_present"
    if s_code == 0 and q_code == 0:
        return hard(
            check, False, "", "The file does not state the position of the volume in the patient."
        )
    if s_code == 0 or q_code == 0:
        return hard(check, True, "The file states the position of the volume in the patient.", "")
    ends = np.array([[*c, 1.0] for c in np.ndindex(2, 2, 2)]) * [
        *(np.array(header.shape[:3]) - 1),
        1,
    ]
    apart = float(np.max(np.linalg.norm((ends @ sform.T - ends @ qform.T)[:, :3], axis=1)))
    return hard(
        check,
        apart <= tol.READER_CORNER_MM,
        "The two position records of the file agree.",
        "The two position records of the file disagree.",
        largest_corner_distance_mm=round(apart, 5),
        tolerance_mm=tol.READER_CORNER_MM,
    )


def _grid(volume: Volume) -> list[GateResult]:
    d = volume.direction
    extent = np.array(volume.shape) * volume.spacing
    # Sideways drift of one axis along another over the whole volume, as for a tilted gantry.
    drift = max(
        abs(float(d[:, a] @ d[:, b])) * float(min(extent[a], extent[b]))
        for a, b in ((0, 1), (0, 2), (1, 2))
    )
    return [
        hard(
            "values_finite",
            bool(np.all(np.isfinite(volume.data))),
            "Every voxel has a value.",
            "Some voxels hold no number.",
        ),
        hard(
            "slice_step_along_normal",
            drift <= tol.POSITION_MM,
            "The grid axes are perpendicular.",
            "The grid axes are not perpendicular, as with a tilted gantry.",
            largest_sideways_shift_mm=round(drift, 5),
            tolerance_mm=tol.POSITION_MM,
        ),
        hard(
            "enough_slices",
            min(volume.shape) >= tol.MIN_SLICES,
            "There are enough slices to form a volume.",
            "There are too few slices to form a volume.",
            n_slices=min(volume.shape),
            minimum=tol.MIN_SLICES,
        ),
    ]
