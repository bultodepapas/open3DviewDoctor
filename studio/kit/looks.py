# SPDX-License-Identifier: GPL-3.0-or-later
"""What a look does to a picture, without Blender: parts, colours, see-through shells, joining.

A look decides light, material and what is seen through. It takes no decision about trust: the
marks of tier, state and partial are the same in every look (docs/design.md, "Looks").
Colours here are linear light unless a name says otherwise. Pictures are (rows, columns, 3).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np

from . import marks

_LEVEL = re.compile(r"vertebrae_([CTLS]\d{1,2})")
_SIDES = {"left", "right"}


# -- what a structure is ----------------------------------------------------------------


def plain(key: str) -> str:
    """The key without its side: left and right look the same."""
    return "_".join(w for w in key.split("_") if w not in _SIDES)


def system_of(key: str, tokens: dict) -> str:
    own = tokens["anatomy"]["structures"].get(plain(key))
    return own["system"] if own else "other"


def part_of(key: str, tokens: dict) -> str:
    """bone, disc, canal, cord, muscle, vessel or organ."""
    part = tokens["look"]["part"]
    return part["keys"].get(plain(key)) or part["systems"][system_of(key, tokens)]


def level_of(key: str) -> str | None:
    """"L3" for the third lumbar vertebra. None for anything that is no single vertebra."""
    found = _LEVEL.fullmatch(key)
    return found.group(1) if found else None


def base_colour(key: str, tokens: dict, stored) -> np.ndarray:
    """The colour of the design tokens, or the one stored in the file for an unknown structure."""
    own = tokens["anatomy"]["structures"].get(plain(key))
    return marks.to_linear(marks.hex_colour(own["colour"])) if own else np.asarray(stored, float)


# -- pictures in layers -----------------------------------------------------------------


@dataclass
class Layer:
    """One surface per pixel: colour, how much it covers (0 to 1), and how far away it is."""

    colour: np.ndarray
    cover: np.ndarray
    depth: np.ndarray


def shell_cover(facing: np.ndarray, finish: dict) -> np.ndarray:
    """How much a shell covers: little where it faces the viewer, much at its edge."""
    edge = (1.0 - np.clip(np.abs(facing), 0.0, 1.0)) ** finish["power"]
    return finish["face"] + (finish["rim"] - finish["face"]) * edge


def join(layers: list[Layer], ground: np.ndarray) -> np.ndarray:
    """The layers over the ground, at every pixel the farthest first."""
    out = np.array(ground, dtype=np.float32)
    if not layers:
        return out
    for rows in _strips(out.shape[0]):
        depth = np.stack([np.where(x.cover[rows] > 0, x.depth[rows], np.inf) for x in layers])
        order = np.argsort(-depth, axis=0, kind="stable")
        colour = np.stack([x.colour[rows] for x in layers])
        cover = np.stack([x.cover[rows] for x in layers])
        for n in range(len(layers)):
            pick = order[n][None]
            c = np.take_along_axis(cover, pick, 0)[0][..., None]
            out[rows] = out[rows] * (1 - c) + np.take_along_axis(colour, pick[..., None], 0)[0] * c
    return out


def _strips(height, rows=256):
    return [slice(n, min(n + rows, height)) for n in range(0, height, rows)]


def blur(picture: np.ndarray, radius: float) -> np.ndarray:
    """A soft blur (three box filters). Works on a smaller copy when the radius is large."""
    step = max(1, int(radius / 6))
    height, width = picture.shape[:2]
    small = picture
    if step > 1:
        h, w = -(-height // step) * step, -(-width // step) * step
        full = np.pad(picture, ((0, h - height), (0, w - width), (0, 0)), mode="edge")
        small = full.reshape(h // step, step, w // step, step, -1).mean(axis=(1, 3))
    reach = max(1, round(radius / step))
    for _ in range(3):
        for axis in (0, 1):
            small = _box(small, reach, axis)
    return small if step == 1 else _larger(small, step)[:height, :width]


def _box(picture, reach, axis):
    pad = [(0, 0)] * picture.ndim
    pad[axis] = (reach + 1, reach)
    total = np.cumsum(np.pad(picture, pad), axis=axis, dtype=np.float64)
    size = picture.shape[axis]
    ends = [np.take(total, np.arange(size) + n, axis=axis) for n in (2 * reach + 1, 0)]
    return ((ends[0] - ends[1]) / (2 * reach + 1)).astype(np.float32)


def _larger(small, step):
    """Back to full size, in straight lines between the small pixels."""
    out = small
    for axis in (0, 1):
        size = out.shape[axis]
        at = np.clip((np.arange(size * step) + 0.5) / step - 0.5, 0, size - 1)
        low = np.floor(at).astype(int)
        high = np.minimum(low + 1, size - 1)
        shape = [1] * out.ndim
        shape[axis] = -1
        part = (at - low).reshape(shape).astype(np.float32)
        out = np.take(out, low, axis) * (1 - part) + np.take(out, high, axis) * part
    return out


def neutral(linear: np.ndarray) -> np.ndarray:
    """Khronos PBR neutral, as in the viewer: only what would be too bright is rolled off."""
    c = np.maximum(linear, 0.0)
    low = c.min(axis=-1, keepdims=True)
    c = c - np.where(low < 0.08, low - 6.25 * low * low, 0.04)
    peak = np.maximum(c.max(axis=-1, keepdims=True), 1e-6)
    top = 1.0 - 0.0576 / (peak + 0.24 - 0.76)
    rolled = c * top / peak
    mix = 1.0 - 1.0 / (0.15 * (peak - top) + 1.0)
    return np.where(peak < 0.76, c, rolled * (1 - mix) + top * mix)


def ground(shape, middle, edge) -> np.ndarray:
    """The background: lighter in the middle than in the corners. Colours in sRGB, 0 to 1."""
    rows, cols = np.mgrid[: shape[0], : shape[1]].astype(np.float32)
    x = (cols / shape[1] - 0.5) * shape[1] / max(shape)
    y = (rows / shape[0] - 0.46) * shape[0] / max(shape)
    far = np.clip((np.hypot(x, y) - 0.1) / 0.62, 0.0, 1.0)
    far = (far * far * (3 - 2 * far))[..., None]
    return marks.to_linear(np.asarray(middle) * (1 - far) + np.asarray(edge) * far)


# -- names beside the column ------------------------------------------------------------


def spread(places, gap):
    """Heights for names, close to ``places`` but at least ``gap`` apart, in the same order."""
    order = np.argsort(places)
    wanted = np.asarray(places, dtype=float)[order]
    # The nearest rising sequence: move groups that would touch to their common middle.
    groups = []
    for n, y in enumerate(wanted - np.arange(len(wanted)) * gap):
        groups.append([y, 1])
        while len(groups) > 1 and groups[-2][0] > groups[-1][0]:
            b, a = groups.pop(), groups.pop()
            groups.append([(a[0] * a[1] + b[0] * b[1]) / (a[1] + b[1]), a[1] + b[1]])
    flat = np.concatenate([[y] * n for y, n in groups]) if groups else np.array([])
    out = np.empty(len(wanted))
    out[order] = flat + np.arange(len(wanted)) * gap
    return out
