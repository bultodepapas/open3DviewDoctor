"""Decode the pixels of a stack and apply the standard rescale."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pydicom
from pydicom.pixels import pixel_array
from pydicom.uid import ExplicitVRBigEndian, ExplicitVRLittleEndian, ImplicitVRLittleEndian

from ..core.volume import Volume
from .geometry import affine_from_positions
from .quiet import quiet_dicom
from .stacks import Stack

_INT32 = np.iinfo(np.int32)


class DecodeError(RuntimeError):
    """The pixel data could not be decoded. The message names the error type only."""


@dataclass(frozen=True)
class RescaleFacts:
    applied: bool
    varies_between_slices: bool
    missing_in: int


def decode_file(path: Path) -> np.ndarray:
    """All frames of a file as (frame, row, column), in stored values."""
    try:
        with quiet_dicom():
            try:
                array = pixel_array(path)
            except AttributeError:
                array = _decode_without_meta(path)
    except Exception as e:  # noqa: BLE001 - decoders raise many types; their text may quote the header
        raise DecodeError(type(e).__name__) from None
    return array[np.newaxis] if array.ndim == 2 else array


def _decode_without_meta(path: Path) -> np.ndarray:
    """A file with no meta group cannot name its transfer syntax, which is then never compressed."""
    ds = pydicom.dcmread(path, force=True)
    if ds.file_meta.get("TransferSyntaxUID"):
        raise ValueError
    implicit, little = ds.original_encoding
    ds.file_meta.TransferSyntaxUID = (
        ImplicitVRLittleEndian
        if implicit
        else ExplicitVRLittleEndian
        if little
        else ExplicitVRBigEndian
    )
    return ds.pixel_array


def load_volume(stack: Stack) -> tuple[Volume, RescaleFacts]:
    """The stack as a volume. Call only when the header checks of gate 1 passed.

    ``slope * stored + intercept`` is applied slice by slice. No vendor-specific scaling is
    applied. Values stay integers when the rescale allows it, otherwise they are float32.
    """
    frames = stack.frames
    rows, cols = frames[0].rows, frames[0].cols
    integral = all(f.slope == 1.0 and f.intercept.is_integer() for f in frames)
    if integral and any(abs(f.intercept) > _INT32.max for f in frames):
        raise DecodeError("ValueOutOfRange")
    data: np.ndarray | None = None
    by_file: dict[Path, list[int]] = {}
    for k, f in enumerate(frames):
        by_file.setdefault(f.path, []).append(k)
    for path, slices in by_file.items():
        stored = decode_file(path)
        for k in slices:
            f = frames[k]
            if f.index >= len(stored) or stored[f.index].shape != (rows, cols):
                raise DecodeError("ShapeMismatch")
            if data is None:
                dtype = np.int32 if integral else np.float32
                data = np.empty((cols, rows, len(frames)), dtype=dtype, order="F")
            plane = stored[f.index].T
            if integral:
                values = plane.astype(np.int64) + int(f.intercept)
                if values.min() < _INT32.min or values.max() > _INT32.max:
                    raise DecodeError("ValueOutOfRange")  # it would wrap around without a word
                data[:, :, k] = values
            else:
                with np.errstate(over="ignore", invalid="ignore"):  # gate 1 refuses the result
                    data[:, :, k] = plane * f.slope + f.intercept
    assert data is not None
    if integral:
        data = _smallest_integer(data)
    facts = RescaleFacts(
        applied=any(f.slope != 1.0 or f.intercept != 0.0 for f in frames),
        varies_between_slices=len({(f.slope, f.intercept) for f in frames}) > 1,
        missing_in=sum(not f.has_rescale for f in frames),
    )
    return Volume(data=data, affine=affine_from_positions(stack)), facts


def _smallest_integer(data: np.ndarray) -> np.ndarray:
    """int16 when the values fit, else int32 as it is."""
    if data.min() >= -32768 and data.max() <= 32767:
        return data.astype(np.int16)
    return data
