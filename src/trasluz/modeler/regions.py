"""The parts of a vertebra, told apart by geometry alone: where a voxel lies beside the canal.

    body    in front of the canal's front wall
    arch    the rest, with all processes
    left, right   of the plane through the middle of the canal and of the body

The canal is a structure of its own in the label map. Without it, or where the picture it gives is not
a clean one, there is no answer: a boundary that was guessed would make the numbers behind it look
better founded than they are. The cord will not do, because it does not touch the canal's front wall.
"""

from __future__ import annotations

import numpy as np

from .evidence import slices_last
from .references import ROWS
from .rundir import RunFolder

CANAL = "spinal_canal"
NAMES = ("body", "arch", "left", "right")
#: The canal's voxels that are needed beside a vertebra.
MIN_VOXELS = 60
#: Share of the canal in front of the line that is called its front wall: a few stray voxels are not.
FRONT = 0.05
#: Degrees by which a vertebra may be turned about the canal before left and right are not clear.
MAX_TURN = 25.0
#: What the body, the arch and each half must hold of the vertebra's voxels, as a share.
MIN_SHARE = 0.1


def of_vertebra(run: RunFolder, key: str) -> dict[str, np.ndarray] | None:
    """The voxels of ``run.evidence(key)``, those around the vertebra too, by region. Body and arch
    share them out, and so do left and right. None: no vertebra with a body, or no clean split."""
    if not any(key in row for row in ROWS):
        return None
    try:
        label = run.structure(CANAL).label
    except KeyError:
        return None
    e, view = run.evidence(key), slices_last(run.labels, run.slice_axis)
    own = e.mask.index_to_patient(np.argwhere(e.mask.data))
    low, high = own.min(axis=0), own.max(axis=0)
    canal = view.index_to_patient(np.argwhere(view.data == label))
    canal = canal[(canal[:, 2] >= low[2]) & (canal[:, 2] <= high[2])]
    if len(canal) < MIN_VOXELS:
        return None
    # The canal's own direction here, upwards: x and y of its middle as a straight line over z.
    middle = canal.mean(axis=0)
    height = canal[:, 2] - middle[2]
    up = np.append((height @ (canal[:, :2] - middle[:2])) / max(float(height @ height), 1e-9), 1.0)
    up /= np.linalg.norm(up)

    def across(way: np.ndarray) -> np.ndarray:
        way = way - (way @ up) * up
        return way / max(float(np.linalg.norm(way)), 1e-9)

    behind = across(np.array([0.0, 1.0, 0.0]))  # LPS: towards the back
    front = np.quantile((canal - middle) @ behind, FRONT)
    body = own[(own - middle) @ behind < front]
    if len(body) < MIN_SHARE * len(own):
        return None
    turned = across(middle - body.mean(axis=0))  # from the middle of the body to that of the canal
    if turned @ behind < np.cos(np.radians(MAX_TURN)):
        return None
    front = np.quantile((canal - middle) @ turned, FRONT)
    to_left = np.cross(turned, up)  # LPS: x grows to the left; back x up = left

    places = e.mask.index_to_patient(np.argwhere(np.ones(e.mask.shape, dtype=bool))) - middle
    in_body = (places @ turned < front).reshape(e.mask.shape)
    on_left = (places @ to_left > 0).reshape(e.mask.shape)
    found = dict(zip(NAMES, (in_body, ~in_body, on_left, ~on_left), strict=True))
    share = [float((e.mask.data & where).sum()) / len(own) for where in found.values()]
    return found if min(share) >= MIN_SHARE else None
