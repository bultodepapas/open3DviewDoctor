"""Measurements on a label map that gates 2 and 3 share. Positions are patient LPS millimetres."""

from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property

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
    at_padding: bool = False  # it ends where the image data ends, inside the grid

    @property
    def key(self) -> str:
        return self.structure.key

    @property
    def offset(self) -> np.ndarray:
        return np.array([s.start for s in self.box])

    def points(self, volume: Volume) -> np.ndarray:
        """LPS positions of the voxel centres, shape (n, 3)."""
        return volume.index_to_patient(np.argwhere(self.mask) + self.offset)


#: Fewer voxels than this against padding can be chance, where a scanner stores air as one value.
MIN_PADDING_CONTACT = 4


def _with_neighbours(mask: np.ndarray) -> np.ndarray:
    """The mask and every voxel that shares a face with it."""
    out = mask.copy()
    for axis in range(3):
        a, b = np.moveaxis(out, axis, 0), np.moveaxis(mask, axis, 0)
        a[1:] |= b[:-1]
        a[:-1] |= b[1:]
    return out


def _padding(image: np.ndarray) -> np.ndarray:
    """Voxels outside the image data: one constant value, reached from the grid's border in a
    straight line through that value alone.

    Resampling, a tilted field of view and a circular one all fill the corners of the grid, so
    the value is read there. After a rescale it need not be the one a DICOM tag names.
    """
    out = np.zeros(image.shape, dtype=bool)
    for value in {image[i, j, k].item() for i in (0, -1) for j in (0, -1) for k in (0, -1)}:
        same = image == value
        for axis in range(3):
            for step in (1, -1):
                turn = (slice(None),) * axis + (slice(None, None, step),)
                out[turn] |= np.logical_and.accumulate(same[turn], axis=axis)
    return out


class _ImageBorder:
    """Finds structures that end at the edge of the image data rather than of the grid."""

    def __init__(self, labels: np.ndarray, image: np.ndarray):
        self.labels = labels
        self.padding = _padding(image)
        self.reach = _with_neighbours(self.padding)

    def cuts(self, box: tuple[slice, ...], mask: np.ndarray) -> bool:
        contact = np.count_nonzero(self.reach[box] & mask)
        return contact >= MIN_PADDING_CONTACT and self._cuts_the_body

    @cached_property
    def _cuts_the_body(self) -> bool:
        """Whether image content that no label explains ends there too.

        A lone object on an empty background touches a constant value all around and is whole.
        Voxels next to a label do not count: they are its own blurred border.
        """
        near = _with_neighbours(_with_neighbours(self.labels > 0))
        other = self.reach & ~self.padding & ~near
        return np.count_nonzero(other) >= MIN_PADDING_CONTACT


def measure(
    label_map: Volume, table: StructureTable, image: Volume | None = None
) -> dict[str, Labelled]:
    """Every structure of ``table`` that has at least one voxel, by key.

    With ``image``, on the same grid, a structure that ends at padding is marked as such.
    """
    data = np.asarray(label_map.data)
    if not np.issubdtype(data.dtype, np.integer):
        raise ValueError("a label map holds integers")
    boxes = ndimage.find_objects(data)
    border = None if image is None else _ImageBorder(data, np.asarray(image.data))
    found = {}
    for s in table.structures:
        box = boxes[s.label - 1] if s.label <= len(boxes) else None
        if box is None:
            continue
        mask = data[box] == s.label
        index = np.argwhere(mask) + [b.start for b in box]
        centroid = label_map.index_to_patient(index.mean(axis=0))
        at_padding = border is not None and border.cuts(box, mask)
        found[s.key] = Labelled(s, box, mask, len(index), centroid, at_padding)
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


def is_cut(label_map: Volume, item: Labelled) -> bool:
    """The structure reaches the edge of the grid, or of the image data inside it."""
    return item.at_padding or bool(outer_faces(label_map, item))
