"""Decode the pixels of a stack and apply the standard rescale."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pydicom
from pydicom.pixels import iter_pixels
from pydicom.uid import ExplicitVRBigEndian, ExplicitVRLittleEndian, ImplicitVRLittleEndian

from ..core.volume import Volume
from .discover import DEFAULT_LIMITS, Limits
from .geometry import affine_from_positions
from .memory import bytes_allowed, is_integral
from .quiet import quiet_dicom
from .stacks import Stack

_INT16 = np.iinfo(np.int16)
_INT32 = np.iinfo(np.int32)


class DecodeError(RuntimeError):
    """The pixel data could not be decoded. The message names the error type only."""


class NeedsMoreMemory(RuntimeError):
    """The values are larger than the header made likely, and widening them does not fit."""

    def __init__(self, needed: int, allowed: int):
        super().__init__("needs more memory")
        self.needed, self.allowed = needed, allowed


@dataclass(frozen=True)
class RescaleFacts:
    applied: bool
    varies_between_slices: bool
    missing_in: int


def decode_frames(path: Path, indices: list[int]) -> Iterator[np.ndarray]:
    """The named frames of a file, one at a time, in stored values."""
    try:
        with quiet_dicom():
            try:
                yield from iter_pixels(path, indices=indices)
            except AttributeError:
                array = _decode_without_meta(path)
                yield from (array[np.newaxis] if array.ndim == 2 else array)[indices]
    except Exception as e:  # noqa: BLE001 - decoders raise many types; their text may quote the header
        raise DecodeError(type(e).__name__) from None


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


def load_volume(stack: Stack, limits: Limits = DEFAULT_LIMITS) -> tuple[Volume, RescaleFacts]:
    """The stack as a volume. Call only when the header checks of gate 1 passed.

    ``slope * stored + intercept`` is applied slice by slice. No vendor-specific scaling is
    applied, and MONOCHROME1 changes nothing: it is a rule for display, not for the values.
    Values stay integers when the rescale allows it, as int16 when they fit and int32 when not;
    otherwise they are float32. Only one decoded frame is held beside the volume.
    """
    frames = stack.frames
    rows, cols = frames[0].rows, frames[0].cols
    integral = is_integral(frames)
    if integral and any(abs(f.intercept) > _INT32.max for f in frames):
        raise DecodeError("ValueOutOfRange")
    data = np.empty(
        (cols, rows, len(frames)), dtype=np.int16 if integral else np.float32, order="F"
    )
    by_file: dict[Path, list[int]] = {}
    for k, f in enumerate(frames):
        by_file.setdefault(f.path, []).append(k)
    for path, slices in by_file.items():
        decoded = decode_frames(path, [frames[k].index for k in slices])
        n = 0
        for k, stored in zip(slices, decoded, strict=False):
            n += 1
            f = frames[k]
            if stored.shape != (rows, cols):
                raise DecodeError("ShapeMismatch")
            plane = stored.T
            if integral:
                values = plane.astype(np.int64) + int(f.intercept)
                low, high = values.min(), values.max()
                if low < _INT32.min or high > _INT32.max:
                    raise DecodeError("ValueOutOfRange")  # it would wrap around without a word
                if data.dtype == np.int16 and (low < _INT16.min or high > _INT16.max):
                    data = _widened(data, limits)
                data[:, :, k] = values
            else:
                with np.errstate(over="ignore", invalid="ignore"):  # gate 1 refuses the result
                    data[:, :, k] = plane * f.slope + f.intercept
        if n != len(slices):
            raise DecodeError("ShapeMismatch")
    facts = RescaleFacts(
        applied=any(f.slope != 1.0 or f.intercept != 0.0 for f in frames),
        varies_between_slices=len({(f.slope, f.intercept) for f in frames}) > 1,
        missing_in=sum(not f.has_rescale for f in frames),
    )
    return Volume(data=data, affine=affine_from_positions(stack)), facts


def _widened(data: np.ndarray, limits: Limits) -> np.ndarray:
    """int32 instead of int16. Both arrays exist for a moment."""
    needed, allowed = data.size * 4, bytes_allowed(limits)
    if allowed is not None and limits.max_memory_bytes is not None:
        needed += data.nbytes  # a fixed budget also covers the array that is there already
    if allowed is not None and needed > allowed:
        raise NeedsMoreMemory(needed, allowed)
    return data.astype(np.int32)
