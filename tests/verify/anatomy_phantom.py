"""A box phantom of the trunk, defined in patient LPS millimetres.

Every structure is a box or a set of boxes, so its position, volume and side are known
exactly. The boxes stand for organs only by name; their sizes are round numbers.
"""

import numpy as np

from trasluz.core.structures import Structure, StructureTable
from trasluz.core.volume import Volume

# key: (centre LPS mm, full size mm). +x is the patient's left, +y the back, +z the head.
TRUNK = {
    "liver": ((-60, -10, 60), (80, 60, 60)),
    "spleen": ((80, 30, 60), (30, 40, 50)),
    "kidney_left": ((50, 40, 10), (30, 30, 50)),
    "kidney_right": ((-50, 40, 5), (30, 30, 50)),
    "aorta": ((14, 20, 0), (12, 12, 160)),
    "inferior_vena_cava": ((-14, 20, 0), (12, 12, 160)),
} | {
    f"vertebrae_{lv}": ((0, 50, z), (36, 24, 20))
    for lv, z in zip(("T11", "T12", "L1", "L2", "L3", "L4", "L5"), range(75, -76, -25), strict=True)
}

EXTENT = np.array([[-115.0, -60.0, -100.0], [115.0, 80.0, 105.0]])


def rotation(axis, degrees):
    a = np.radians(degrees)
    c, s = np.cos(a), np.sin(a)
    i, j = [k for k in range(3) if k != axis]
    r = np.eye(3)
    r[i, i], r[i, j], r[j, i], r[j, j] = c, -s, s, c
    return r


def _grid(direction, spacing):
    """An affine and shape whose field of view covers EXTENT."""
    linear = np.asarray(direction, float) * np.asarray(spacing, float)
    corners = np.array([[x, y, z] for x in EXTENT[:, 0] for y in EXTENT[:, 1] for z in EXTENT[:, 2]])
    index = corners @ np.linalg.inv(linear).T
    low, high = index.min(axis=0), index.max(axis=0)
    affine = np.eye(4)
    affine[:3, :3] = linear
    affine[:3, 3] = linear @ low
    return affine, tuple(int(n) for n in np.ceil(high - low) + 1)


_LPS = np.eye(3)
_SAGITTAL = np.array([[0.0, 0, 1], [1, 0, 0], [0, -1, 0]])  # i back, j feet, k left

GRIDS = {
    "axial_lps": _grid(_LPS, (2, 2, 2.5)),
    "nifti_ras": _grid(np.diag([-1.0, -1, 1]), (2, 2, 2.5)),
    "negative_determinant": _grid(np.diag([-1.0, 1, 1]), (2, 2, 2.5)),
    "sagittal_thick": _grid(_SAGITTAL, (2, 2, 4.4)),
    "sagittal_reversed": _grid(_SAGITTAL * [1, 1, -1], (2, 2, 4.4)),
    "oblique": _grid(rotation(2, 12) @ rotation(0, 15), (2, 2, 2.5)),
}


def side(key):
    return next((s for s in ("left", "right") if s in key.split("_")), None)


def table_for(keys):
    return StructureTable(
        structures=[
            Structure(label=i + 1, key=k, clinical_name=k, name_en=k, name_es=k, side=side(k), model="phantom")
            for i, k in enumerate(keys)
        ]
    )


def build(parts=None, grid="axial_lps"):
    """Label map and table. ``parts`` maps a key to one box or a list of boxes."""
    parts = TRUNK if parts is None else parts
    affine, shape = GRIDS[grid]
    data = np.zeros(shape, dtype=np.uint8)
    volume = Volume(data=data, affine=affine)
    points = volume.index_to_patient(np.argwhere(np.ones(shape, bool))).reshape(*shape, 3)
    for label, boxes in enumerate(parts.values(), start=1):
        for centre, size in boxes if isinstance(boxes, list) else [boxes]:
            inside = np.all(np.abs(points - np.array(centre, float)) <= np.array(size) / 2, axis=-1)
            data[inside] = label
    return volume, table_for(parts)


def lateral_axis(volume):
    return int(np.argmax(np.abs(volume.direction[0])))


def mirrored(volume):
    """The same affine over an array flipped left to right: a scan stored the wrong way round."""
    return volume.with_data(np.flip(volume.data, axis=lateral_axis(volume)).copy())


def swap_labels(volume, table, keys=None):
    """Exchange the labels of left and right members, as a model does on a mirrored scan."""
    data = volume.data.copy()
    for s in table.structures:
        if s.side == "left" and (keys is None or s.key in keys):
            other = table.by_key(s.key.replace("left", "right")).label
            data[volume.data == s.label], data[volume.data == other] = other, s.label
    return volume.with_data(data)
