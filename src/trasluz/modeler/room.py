"""Where in the images a part of a structure could lie that its outlines do not hold.

``Evidence`` ends a few pixels around the structure, which is enough for its own surface. A process
that the outlines miss reaches further, so this looks at a wider piece of the same label map.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from trasluz.core.volume import Volume

from .evidence import signed_outline, slices_last

#: How far around the structure, in mm: as far as any inferred part may reach, and a little more.
AROUND_MM = 48.0
#: Distances to other structures are not told beyond this, in mm.
FAR_MM = 10.0


@dataclass(frozen=True)
class Room:
    """The label map around one structure, slice axis last. Every voxel lies in the images."""

    labels: Volume
    label: int
    start: tuple[int, int, int]
    """Index of its first voxel in the whole map, slice axis last."""

    @classmethod
    def of(cls, labels: Volume, label: int, slice_axis: int, around_mm: float = AROUND_MM) -> Room:
        view = slices_last(labels, slice_axis)
        where = np.argwhere(view.data == label)
        if not len(where):
            raise ValueError(f"label {label} has no voxel")
        more = np.ceil(around_mm / np.array(view.spacing)).astype(int)
        low = np.maximum(where.min(axis=0) - more, 0)
        high = np.minimum(where.max(axis=0) + more + 1, view.shape)
        affine = view.affine.copy()
        affine[:3, 3] = view.index_to_patient(low)
        part = view.data[tuple(slice(a, b) for a, b in zip(low, high, strict=True))]
        return cls(Volume(part, affine), label, tuple(int(v) for v in low))

    @property
    def own(self) -> np.ndarray:
        return self.labels.data == self.label

    @property
    def taken(self) -> np.ndarray:
        """Voxels of any other structure."""
        return (self.labels.data != 0) & ~self.own

    def free_mm(self) -> np.ndarray:
        """Distance on each slice to the nearest other structure, positive outside it."""
        away = -signed_outline(self.taken, self.labels.spacing[:2])
        return np.clip(away, -FAR_MM, FAR_MM).astype(np.float32)

    def for_the_box(self) -> dict[str, np.ndarray]:
        """What a modelling step gets of it: distances and no names. See ``studio/modeler/infer.py``."""
        top = np.array(self.labels.shape) - 0.5
        return {
            "room_free": self.free_mm(),
            "room_affine": self.labels.affine,
            "room_ends": np.column_stack([np.full(3, -0.5), top]),
        }
