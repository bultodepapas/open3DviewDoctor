"""How the images of a thick series are handed to TotalSegmentator, and how its labels are read back.

TotalSegmentator (2.18.0) takes the images to the grid of its model with the centres of the first and
the last sample kept in place, and brings the labels back with their outer edges kept in place. On
samples as fine as the grid the two agree. On thick slices they do not: a slice gets the outline that
the model saw beside it, up to half the difference between slice interval and grid at the ends of the
series. With slices 4.5 mm apart and a grid of 1.5 mm that is 1.5 mm.

Here the samples between the slices are put in beforehand (cubic, along the slice axis), so that both
ways have next to nothing left to do on that axis. An odd number of samples per slice keeps every slice
of the scan as one of them, and only those are read back. What lies between is a private input of the
model: it is never written next to the results.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import ndimage

from trasluz.core.volume import Volume

#: Names this way of doing it. Labels made in another way are not mixed with these (``fuse.again``).
RULE = "slices-between-1"


@dataclass(frozen=True)
class HandedOver:
    """The images as the model gets them."""

    images: Volume | None
    """None: the images of the scan as they are."""
    axis: int
    per_slice: int
    spacing_mm: float

    @property
    def record(self) -> dict[str, str | int | float | None]:
        return {
            "handed_over": "as_they_are" if self.images is None else "filled_along_slice_axis",
            "handed_over_method": None if self.images is None else "cubic",
            "handed_over_spacing_mm": round(self.spacing_mm, 4),
            "handed_over_samples_per_slice": self.per_slice,
            "handed_over_rule": RULE,
        }

    def at_the_slices(self, labels: np.ndarray) -> np.ndarray:
        """The labels at the slices of the scan."""
        n = self.per_slice
        pick = [slice(None)] * 3
        pick[self.axis] = slice(n // 2, None, n)
        return np.ascontiguousarray(labels[tuple(pick)])


def samples_per_slice(interval_mm: float, model_mm: float) -> int:
    """The odd number that brings the samples nearest to the model's grid."""
    most = max(int(np.ceil(interval_mm / model_mm)) + 1, 1)
    return min(range(1, most + 1, 2), key=lambda n: (abs(interval_mm / n - model_mm), n))


def hand_over(images: Volume, model_mm: float) -> HandedOver:
    """Slices thicker than the model's grid get samples in between; anything else stays as it is."""
    axis = int(np.argmax(images.spacing))
    interval = float(images.spacing[axis])
    n = samples_per_slice(interval, model_mm) if images.shape[axis] > 1 else 1
    if n == 1:
        return HandedOver(None, axis, 1, interval)
    given = np.asarray(images.data)
    count = images.shape[axis]
    at = (np.arange(count * n) - n // 2) / n
    # What each slice adds to each sample: the same for every pixel, so worked out once.
    shares = [ndimage.map_coordinates(one, [at], order=3, mode="nearest") for one in np.eye(count)]
    fine = np.tensordot(given.astype(np.float32), np.array(shares, np.float32), axes=(axis, 0))
    fine = np.moveaxis(fine, 2, axis)
    # A cubic goes a little past the values it runs through.
    fine = np.clip(fine, given.min(), given.max())
    if np.issubdtype(given.dtype, np.integer):
        fine = np.rint(fine)
    first = np.zeros(3)
    first[axis] = at[0]
    affine = images.affine.copy()
    affine[:3, 3] = images.index_to_patient(first)
    affine[:3, axis] /= n
    return HandedOver(Volume(np.ascontiguousarray(fine.astype(given.dtype)), affine), axis, n, interval / n)


__all__ = ["RULE", "HandedOver", "hand_over", "samples_per_slice"]
