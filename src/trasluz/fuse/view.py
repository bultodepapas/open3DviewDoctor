"""What a registered second series shows, on the grid the first one is filled in on."""

from __future__ import annotations

import numpy as np
from scipy import ndimage

from trasluz.core.volume import Volume
from trasluz.prepare.interpolate import interpolate_labels, needs_filling
from trasluz.prepare.records import SideView

#: Weight halfway between two slices of the second series; it is 1 on them.
HALFWAY_WEIGHT = 0.7
#: Distances beyond this (mm) say only "inside" or "outside".
_FAR = 3.0


def side_view(
    labels: Volume, outline: Volume | None, matrix: np.ndarray, grid: Volume, spacing_mm: float = 1.0
) -> SideView:
    """``labels`` and ``outline`` of the second series on its own grid, ``matrix`` from the first
    series to the second (LPS mm), ``grid`` as ``prepare.filled_grid`` gives it."""
    axis = int(np.argmax(labels.spacing))
    if needs_filling(labels, spacing_mm):
        full = interpolate_labels(labels, target_spacing_mm=spacing_mm, outline=outline, subvoxel=True)
        fine, away = full.volume, full.outline
    else:
        half = min(labels.spacing) / 2
        fine, away = labels, outline or labels.with_data(np.full(labels.shape, half, np.float32))
    there = np.linalg.inv(fine.affine) @ matrix @ grid.affine  # index of grid to index of fine
    back = np.linalg.inv(there)

    best = np.full(grid.shape, -_FAR, np.float32)
    won = np.zeros(grid.shape, labels.data.dtype)
    for value, box in enumerate(ndimage.find_objects(fine.data.astype(np.int32)), start=1):
        if box is None:
            continue
        room = tuple(
            slice(max(int(b.start - _FAR / s) - 1, 0), int(b.stop + _FAR / s) + 1)
            for b, s in zip(box, fine.spacing, strict=True)
        )
        near = np.minimum(away.data[room].astype(np.float32), _FAR)
        signed = np.where(fine.data[room] == value, near, -near)
        low = np.array([r.start for r in room])
        ends = np.stack(np.meshgrid(*[(r.start, r.stop) for r in room], indexing="ij"), -1)
        at = ends.reshape(-1, 3) @ back[:3, :3].T + back[:3, 3]
        lo = np.clip(np.floor(at.min(0)), 0, grid.shape).astype(int)
        hi = np.clip(np.ceil(at.max(0)) + 1, 0, grid.shape).astype(int)
        if np.any(hi <= lo):
            continue
        put = tuple(slice(a, b) for a, b in zip(lo, hi, strict=True))
        ijk = np.meshgrid(*[np.arange(a, b) for a, b in zip(lo, hi, strict=True)], indexing="ij")
        spots = [
            sum(there[c, a] * ijk[a] for a in range(3)) + there[c, 3] - low[c] for c in range(3)
        ]
        seen = ndimage.map_coordinates(signed, spots, order=1, mode="constant", cval=-_FAR)
        better = seen > best[put]
        best[put][better] = seen[better]
        won[put][better & (seen > 0)] = value

    to_slices = np.linalg.inv(labels.affine) @ matrix @ grid.affine
    ijk = np.meshgrid(*map(np.arange, grid.shape), indexing="ij", sparse=True)
    weight = np.ones(grid.shape, np.float32)
    for c in range(3):
        q = sum(to_slices[c, a] * ijk[a] for a in range(3)) + to_slices[c, 3]
        if c == axis:
            weight = weight * (1 - 2 * (1 - HALFWAY_WEIGHT) * np.abs(q - np.rint(q)))
        # Nothing at the border, all of it one slice (or 5 pixels) further in.
        fade = 1.0 if c == axis else 5.0
        weight = weight * np.clip((np.minimum(q, labels.shape[c] - 1 - q) + 0.5) / fade, 0, 1)
    near = np.maximum(np.abs(best), 1e-3)
    return SideView(
        grid.with_data(won), grid.with_data(near.astype(np.float32)), grid.with_data(weight.astype(np.float32))
    )
