# SPDX-License-Identifier: GPL-3.0-or-later
"""Draws the trust marks of docs/design.md on a rendered picture. numpy only, no Blender.

Marks are drawn on the picture, never on the mesh: an outline made with a modifier or a
hatch made with displacement would be geometry nobody measured. Pictures here are arrays
(rows from the top, columns, channels) of sRGB values from 0 to 1.
"""

from __future__ import annotations

import numpy as np

_LUMA = np.array([0.2126, 0.7152, 0.0722])


def to_srgb(linear):
    linear = np.clip(linear, 0.0, 1.0)
    return np.where(
        linear <= 0.0031308, 12.92 * linear, 1.055 * linear ** (1 / 2.4) - 0.055
    ).astype(linear.dtype)


def to_linear(srgb):
    srgb = np.asarray(srgb, dtype=np.float64)
    return np.where(srgb <= 0.04045, srgb / 12.92, ((srgb + 0.055) / 1.055) ** 2.4)


def hex_colour(text: str) -> np.ndarray:
    return np.array([int(text[i : i + 2], 16) for i in (1, 3, 5)]) / 255.0


def shift_lightness(linear, by):
    """Lighter or darker by a step of cube-root lightness, hue kept. Linear in, linear out."""
    light = np.cbrt(np.maximum(linear @ _LUMA, 1e-4))[..., None]
    return linear * (np.maximum(light + by, 0.0) / light) ** 3


def scale_chroma(linear, by):
    grey = (linear @ _LUMA)[..., None]
    return grey + (linear - grey) * by


# -- lines ------------------------------------------------------------------------------


def thicken(mask: np.ndarray, radius: float) -> np.ndarray:
    """The mask grown by a disc."""
    reach = int(radius)
    out = mask.copy()
    height, width = mask.shape
    for dy in range(-reach, reach + 1):
        for dx in range(-reach, reach + 1):
            if (dx or dy) and dx * dx + dy * dy <= radius * radius:
                to = np.s_[max(dy, 0) : height + min(dy, 0), max(dx, 0) : width + min(dx, 0)]
                of = np.s_[max(-dy, 0) : height + min(-dy, 0), max(-dx, 0) : width + min(-dx, 0)]
                out[to] |= mask[of]
    return out


def borders(ids: np.ndarray) -> np.ndarray:
    """True on both sides of every change of value: a line two pixels wide."""
    out = np.zeros(ids.shape, dtype=bool)
    across, down = ids[:, 1:] != ids[:, :-1], ids[1:] != ids[:-1]
    out[:, 1:] |= across
    out[:, :-1] |= across
    out[1:] |= down
    out[:-1] |= down
    return out


def outline(ids: np.ndarray, width: float) -> np.ndarray:
    return thicken(borders(ids), max(width - 2.0, 0.0) / 2)


def boxes(ids: np.ndarray, highest: int, margin: int) -> dict[int, tuple[slice, slice]]:
    """The part of the picture that holds each number, with a margin."""
    height, width = ids.shape
    found = {}
    by_row = np.zeros((highest + 1, height), dtype=bool)
    by_col = np.zeros((highest + 1, width), dtype=bool)
    rows, cols = np.nonzero(ids)
    by_row[ids[rows, cols], rows] = True
    by_col[ids[rows, cols], cols] = True
    for number in np.flatnonzero(by_row.any(axis=1)).tolist():
        r, c = np.flatnonzero(by_row[number]), np.flatnonzero(by_col[number])
        found[number] = np.s_[
            max(r[0] - margin, 0) : r[-1] + 1 + margin, max(c[0] - margin, 0) : c[-1] + 1 + margin
        ]
    return found


def contours(mask: np.ndarray) -> list[np.ndarray]:
    """Closed loops of pixel corners (row, column) around the mask, holes included."""
    m = np.pad(mask, 1).astype(np.int8)
    follow: dict[tuple[int, int], list[tuple[int, int]]] = {}
    # Each step keeps the mask on the same side, so steps join into closed loops.
    rows, cols = np.nonzero(np.diff(m, axis=0))
    for r, c in zip(rows.tolist(), cols.tolist(), strict=True):
        a, b = (r, c - 1), (r, c)
        inside_below = m[r + 1, c] == 1
        start, end = (a, b) if inside_below else (b, a)
        follow.setdefault(start, []).append(end)
    rows, cols = np.nonzero(np.diff(m, axis=1))
    for r, c in zip(rows.tolist(), cols.tolist(), strict=True):
        a, b = (r - 1, c), (r, c)
        inside_right = m[r, c + 1] == 1
        start, end = (b, a) if inside_right else (a, b)
        follow.setdefault(start, []).append(end)
    loops = []
    while follow:
        first = next(iter(follow))
        at, loop = first, []
        while True:
            loop.append(at)
            ends = follow[at]
            after = ends.pop()
            if not ends:
                del follow[at]
            at = after
            if at == first:
                break
        loops.append(np.array(loop))
    return loops


def dashed_outline(mask: np.ndarray, width: float, on: float, off: float) -> np.ndarray:
    """Dashes along the edge of the mask, a whole number of them per loop."""
    out = np.zeros(mask.shape, dtype=bool)
    height, wide = mask.shape
    for loop in contours(mask):
        # Pixel steps overstate the length of a slanted edge, so measure along a smoothed copy.
        window = min(9, len(loop))
        ring = np.concatenate([loop[-(window // 2) :], loop, loop[: window - 1 - window // 2]])
        ring = ring if window > 1 else loop
        smooth = np.stack(
            [np.convolve(ring[:, i], np.ones(window) / window, "valid") for i in (0, 1)], axis=1
        )[: len(loop)]
        step = np.linalg.norm(np.diff(smooth, axis=0, append=smooth[:1]), axis=1)
        length = step.sum()
        if length < 2 * (on + off):
            continue  # a speck: too short to read as dashes, and its edge line is drawn anyway
        period = length / round(length / (on + off))
        along = np.concatenate([[0.0], np.cumsum(step)[:-1]])
        drawn = loop[along % period < period * on / (on + off)]
        out[np.clip(drawn[:, 0], 0, height - 1), np.clip(drawn[:, 1], 0, wide - 1)] = True
    return thicken(out, width / 2)


# -- patterns ---------------------------------------------------------------------------


def _stripe(along, pitch, width):
    distance = np.abs((along / pitch) % 1.0 - 0.5) * pitch
    return np.clip(width / 2 + 0.5 - distance, 0.0, 1.0)


def hatch(shape, pitch, width, *, falling: bool) -> np.ndarray:
    """Slanted lines at 45 degrees, fixed to the picture: 0 between lines, 1 on a line."""
    rows, cols = np.mgrid[: shape[0], : shape[1]].astype(np.float64)
    return _stripe((cols - rows if falling else cols + rows) * np.sqrt(0.5), pitch, width)


def stipple(shape, pitch, dot) -> np.ndarray:
    rows, cols = np.mgrid[: shape[0], : shape[1]].astype(np.float64)
    away = np.hypot((rows / pitch) % 1.0 - 0.5, (cols / pitch) % 1.0 - 0.5) * pitch
    return np.clip(dot / 2 + 0.5 - away, 0.0, 1.0)


def dots(shape, pitch, dot) -> np.ndarray:
    """Dots in rows, every second row moved by half a step: 0 between them, 1 on a dot."""
    rows, cols = np.mgrid[: shape[0], : shape[1]].astype(np.float32)
    down = rows / pitch
    across = cols / pitch + 0.5 * (np.floor(down) % 2)
    away = np.hypot(down % 1.0 - 0.5, across % 1.0 - 0.5) * pitch
    return np.clip(dot / 2 + 0.5 - away, 0.0, 1.0)


def slice_lines(level: np.ndarray, width: float, min_spacing: float) -> np.ndarray:
    """A line where ``level`` (position along the slice axis, in slices) is a whole number.

    Lines closer than ``min_spacing`` pixels are thinned to every 2nd, 4th, 8th slice.
    """
    down, across = np.gradient(level)
    per_pixel = np.maximum(np.hypot(down, across), 1e-6)
    every = np.exp2(np.maximum(0.0, np.ceil(np.log2(min_spacing * per_pixel))))
    distance = np.abs((level / every + 0.5) % 1.0 - 0.5) * every / per_pixel
    return np.clip(width / 2 + 0.5 - distance, 0.0, 1.0)


def on_cut_face(index, normal, shape, tolerance_voxels, tolerance_deg) -> np.ndarray:
    """Where a surface lies on the edge of the scan and runs along it: the images end there.

    ``index`` is the position in voxels and ``normal`` the direction the face looks, in the
    axes of the voxel grid. Voxel centres are whole numbers, so the scan runs from -0.5 to
    size - 0.5 on each axis.
    """
    size = np.asarray(shape, dtype=np.float64)
    near = np.minimum(np.abs(index + 0.5), np.abs(size - 0.5 - index)) <= tolerance_voxels
    facing = np.abs(normal) >= np.cos(np.radians(tolerance_deg))
    return np.any(near & facing, axis=-1)


def half_size(picture: np.ndarray) -> np.ndarray:
    """Average of each 2 x 2 block: every picture is drawn at twice its size."""
    h, w = picture.shape[0] // 2, picture.shape[1] // 2
    return picture[: 2 * h, : 2 * w].reshape(h, 2, w, 2, -1).mean(axis=(1, 3))


# -- layout -----------------------------------------------------------------------------


def side_letters(lateral: float, near_left: float, reach: float, gap: float):
    """Where "R" and "L" go for a camera, as [(letter, x)], x from the middle to the right.

    ``lateral`` is how far the patient's left points to the right of the picture (-1 to 1) and
    ``near_left`` how far it points at the camera. Each letter keeps to its own side of the
    body as the camera moves. When both would meet in the middle only the side that faces the
    camera is named, because the other letter would be read as belonging to it.
    """
    left = lateral * reach
    if 2 * abs(left) >= gap:
        return [("L", left), ("R", -left)]
    return [("L", left)] if near_left > 0 else [("R", -left)]


def bar_length_mm(width_mm: float) -> int:
    """The longest of 1, 2, 5, 10, 20, 50, 100 or 200 mm that fits in a quarter of the picture."""
    fits = [n for n in (1, 2, 5, 10, 20, 50, 100, 200) if n <= width_mm / 4]
    if not fits:
        raise ValueError("the model is too small for a scale bar")
    return fits[-1]
