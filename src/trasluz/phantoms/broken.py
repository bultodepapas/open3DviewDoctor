"""Deliberately broken data. Each helper makes one fault that a gate must catch."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from trasluz.core.volume import Volume


@dataclass(frozen=True)
class SliceStack:
    """A stack whose slices need not be evenly spaced.

    ``volume.affine`` is what a reader that trusts even spacing would assume.
    ``positions_lps_mm`` (n, 3) is where the first voxel of each slice truly was.
    """

    volume: Volume
    axis: int
    positions_lps_mm: np.ndarray


def slice_positions(volume: Volume, axis: int = 2) -> np.ndarray:
    """LPS position of voxel (0, 0) of every slice along ``axis``."""
    idx = np.zeros((volume.shape[axis], 3))
    idx[:, axis] = np.arange(volume.shape[axis])
    return volume.index_to_patient(idx)


def mirror_without_affine(volume: Volume, axis: int = 0) -> Volume:
    """Reverse the array along ``axis`` and keep the affine: a true mirror of the patient."""
    return volume.with_data(np.flip(volume.data, axis=axis).copy())


def _restack(volume: Volume, axis: int, order: np.ndarray) -> SliceStack:
    data = np.take(volume.data, order, axis=axis)
    positions = slice_positions(volume, axis)[order]
    return SliceStack(Volume(data=data, affine=volume.affine), axis, positions)


def drop_slice(volume: Volume, index: int, axis: int = 2) -> SliceStack:
    """Remove one inner slice. Everything after it moves one slice too close."""
    if not 0 < index < volume.shape[axis] - 1:
        raise ValueError("drop an inner slice: a missing end slice leaves no gap to detect")
    return _restack(volume, axis, np.delete(np.arange(volume.shape[axis]), index))


def duplicate_slice(volume: Volume, index: int, axis: int = 2) -> SliceStack:
    """Repeat one slice. Two slices then claim the same position."""
    order = np.arange(volume.shape[axis])
    return _restack(volume, axis, np.insert(order, index, index))
