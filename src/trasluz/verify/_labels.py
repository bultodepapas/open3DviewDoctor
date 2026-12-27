"""Measurements on a label map that gates 2 and 3 share. Positions are patient LPS millimetres."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import ndimage

from trasluz.core.structures import Structure, StructureTable
from trasluz.core.volume import Volume


@dataclass(frozen=True)
class Labelled:
    """One structure as it lies in the grid."""

    structure: Structure
    box: tuple[slice, slice, slice]
    mask: np.ndarray  # boolean, cropped to ``box``
    n_voxels: int
    centroid: np.ndarray

    @property
    def key(self) -> str:
        return self.structure.key

    @property
    def offset(self) -> np.ndarray:
        return np.array([s.start for s in self.box])

    def points(self, volume: Volume) -> np.ndarray:
        """LPS positions of the voxel centres, shape (n, 3)."""
        return volume.index_to_patient(np.argwhere(self.mask) + self.offset)


def measure(label_map: Volume, table: StructureTable) -> dict[str, Labelled]:
    """Every structure of ``table`` that has at least one voxel, by key."""
    data = np.asarray(label_map.data)
    if not np.issubdtype(data.dtype, np.integer):
        raise ValueError("a label map holds integers")
    boxes = ndimage.find_objects(data)
    found = {}
    for s in table.structures:
        box = boxes[s.label - 1] if s.label <= len(boxes) else None
        if box is None:
            continue
        mask = data[box] == s.label
        index = np.argwhere(mask) + [b.start for b in box]
        found[s.key] = Labelled(s, box, mask, len(index), label_map.index_to_patient(index.mean(axis=0)))
    return found


def partner_key(key: str) -> str | None:
    """The key of the right member for a left one: ``rib_left_3`` gives ``rib_right_3``."""
    parts = key.split("_")
    if "left" not in parts:
        return None
    parts[parts.index("left")] = "right"
    return "_".join(parts)


def pairs(found: dict[str, Labelled]) -> list[tuple[Labelled, Labelled]]:
    """(left, right) for each paired structure with both members present."""
    out = []
    for key, item in found.items():
        other = partner_key(key)
        if other in found:
            out.append((item, found[other]))
    return out


def outer_faces(label_map: Volume, item: Labelled) -> list[tuple[int, int]]:
    """Faces of the grid the structure reaches, as (axis, 0 for the first layer or 1 for the last)."""
    faces = []
    for axis, s in enumerate(item.box):
        if s.start == 0:
            faces.append((axis, 0))
        if s.stop == label_map.shape[axis]:
            faces.append((axis, 1))
    return faces
