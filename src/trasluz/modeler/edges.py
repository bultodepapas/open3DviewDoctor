"""How far the image's own edge lies from each outline, on the slices that show a structure.

The box of a modelling step never holds a picture. What it gets from the images is this: one distance
per pixel, up to a pixel, positive where the edge lies outside the outline. Where the picture has no
clear edge the distance is zero, and so it is far from the outline.
"""

from __future__ import annotations

import numpy as np
from scipy import ndimage
from scipy.spatial import cKDTree

from trasluz.core.volume import Volume
from trasluz.simulate.edges import edges_near
from trasluz.simulate.looks import level_lines
from trasluz.simulate.section import Rim, resampled

from .evidence import Evidence, slices_last

#: Pixels: how far an edge may be, over how long a stretch of outline it is averaged, and how far
#: from the outline the distance is still written down.
LIMIT_PX, ALONG_PX, BESIDE_PX = 1.0, 3.0, 4.0
#: At least this share of the stretch must have an edge.
FOUND = 0.5


def pictures(e: Evidence, image: Volume, slice_axis: int) -> np.ndarray:
    """The images on the grid of the evidence; NaN outside them."""
    view = slices_last(image, slice_axis)
    start = np.rint(view.patient_to_index(e.mask.index_to_patient(np.zeros(3)))).astype(int)
    out = np.full(e.mask.shape, np.nan, dtype=np.float32)
    low = np.maximum(start, 0)
    high = np.minimum(start + e.mask.shape, view.shape)
    if (high > low).all():
        to = tuple(slice(a, b) for a, b in zip(low - start, high - start, strict=True))
        out[to] = view.data[tuple(slice(a, b) for a, b in zip(low, high, strict=True))]
    return out


def edge_shift(e: Evidence, image: Volume, slice_axis: int) -> np.ndarray | None:
    """Per pixel of each slice, in mm: the nearest outline's distance to the image's edge."""
    picture = pictures(e, image, slice_axis)
    out = np.zeros(e.mask.shape, dtype=np.float32)
    pitch = np.array(e.mask.spacing[:2])
    limit = LIMIT_PX * float(pitch.max())
    any_found = False
    for k in e.slices:
        grey = picture[:, :, k]
        if not np.isfinite(grey).any():
            continue
        grey = np.where(np.isfinite(grey), grey, np.nanmedian(grey))
        field = np.clip(e.outline[:, :, k], -50, 50)
        slope = np.stack(np.gradient(field, *pitch), axis=-1)
        spots, shifts, trusts = [], [], []
        for line in level_lines(field):
            s, n = resampled(line, pitch, float(pitch.min()) / 2)
            if len(s) < 8:
                continue
            at = np.rint(s).astype(int)
            down = slope[at[:, 0], at[:, 1]]
            if (n * down).sum() > 0:  # the outline's distance falls outwards
                n = -n
            found = edges_near(grey, pitch, Rim(s, n, float(pitch.min()) / 2), 1.5 * limit)
            ok = found.found & (np.abs(found.offset_mm) <= 1.5 * limit)
            wide = 2 * ALONG_PX
            weight = ndimage.gaussian_filter1d(ok.astype(float), wide, mode="wrap")
            value = ndimage.gaussian_filter1d(np.where(ok, found.offset_mm, 0.0), wide, mode="wrap")
            spots.append(s)
            shifts.append(np.where(weight > FOUND, value / np.maximum(weight, 1e-6), 0.0))
            trusts.append(ok.any())
        if not spots or not any(trusts):
            continue
        any_found = True
        near = np.argwhere(np.abs(field) <= BESIDE_PX * pitch.max())
        away, which = cKDTree(np.concatenate(spots) * pitch).query(near * pitch)
        value = np.clip(np.concatenate(shifts)[which], -limit, limit)
        fade = np.clip(2 - away / (0.5 * BESIDE_PX * pitch.max()), 0, 1)
        out[near[:, 0], near[:, 1], k] = value * fade
    return out if any_found else None
