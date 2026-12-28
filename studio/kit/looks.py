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


def owner_of(key: str) -> str:
    """The structure that a separate part belongs to: "vertebrae_L5" for "vertebrae_L5__beyond"."""
    return key.partition("__")[0]


def plain(key: str) -> str:
    """The key without its part and its side: left and right look the same."""
    return "_".join(w for w in owner_of(key).split("_") if w not in _SIDES)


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


def _around(picture, reach, best):
    """The least or the most (``best``: np.min or np.max) within ``reach`` pixels, in a square."""
    for axis in (0, 1):
        pad = [(reach, reach) if n == axis else (0, 0) for n in (0, 1)]
        wide = np.lib.stride_tricks.sliding_window_view(
            np.pad(picture, pad, mode="edge"), 2 * reach + 1, axis=axis
        )
        picture = best(wide, axis=-1)
    return picture


def slits(depth, one, other, reach: int, deep: float):
    """The pixels where one looks through a slit between two kinds of structures that touch, and
    for each the pixel beside the slit that is nearest: (rows, columns, their rows, their columns).

    ``one`` and ``other`` mark the pixels of the two kinds. A slit is at most ``2 * reach`` pixels
    wide, has both kinds beside it, and what is seen in it lies more than ``deep`` behind them.
    """
    nearer = _around(_around(depth, reach, np.min), reach, np.max)
    beside = _around(one, 2 * reach, np.max) & _around(other, 2 * reach, np.max)
    found = (depth - nearer > deep) & beside
    rows, cols = np.nonzero(found)
    # Beside the slit there is something within reach: the nearest of it, and at the slit's own depth
    # nothing is taken over.
    ring = [(r, c) for r in range(-2 * reach, 2 * reach + 1) for c in range(-2 * reach, 2 * reach + 1)]
    from_row, from_col = rows.copy(), cols.copy()
    open_yet = np.ones(len(rows), bool)
    for r, c in sorted(ring, key=lambda rc: rc[0] ** 2 + rc[1] ** 2):
        if not open_yet.any():
            break
        there_r = np.clip(rows + r, 0, depth.shape[0] - 1)
        there_c = np.clip(cols + c, 0, depth.shape[1] - 1)
        good = open_yet & ~found[there_r, there_c] & (one | other)[there_r, there_c]
        good &= np.abs(depth[there_r, there_c] - nearer[rows, cols]) < deep
        from_row[good], from_col[good] = there_r[good], there_c[good]
        open_yet &= ~good
    done = ~open_yet
    return rows[done], cols[done], from_row[done], from_col[done]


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


# -- shapes -----------------------------------------------------------------------------


def soft_normals(points, corners, shading):
    """Directions averaged with those around them, as ``softNormals`` in web/js/scene.js does.

    Only light uses them. None when the triangles are too large for it to matter.
    """
    a, b, c = (points[corners[:, n]].astype(np.float64) for n in range(3))
    edge = max(1000 * float(np.linalg.norm(a - b, axis=1).mean()), 1e-3)
    rounds = min(shading["max_rounds"], round((shading["soften_mm"] / edge) ** 2))
    if rounds < 1:
        return None
    now = _gather(np.cross(b - a, c - a), corners, len(points))
    for _ in range(rounds):
        now = _gather(now[corners].sum(axis=1), corners, len(points))
    return now.astype(np.float32)


def _gather(per_triangle, corners, count):
    """At each point the sum over its triangles, made one long."""
    out = np.zeros((count, 3))
    for n in range(3):
        for k in range(3):
            out[:, k] += np.bincount(corners[:, n], per_triangle[:, k], count)
    return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-30)


def touches(points, others, reach) -> bool:
    """Whether two surfaces come within ``reach`` of each other, judged on some of their points."""
    if ((points.min(0) - reach > others.max(0)) | (others.min(0) - reach > points.max(0))).any():
        return False
    a, b = (p[:: max(1, len(p) // 3000)] for p in (points, others))
    return any(
        (((a[n : n + 256, None] - b[None]) ** 2).sum(-1) < reach * reach).any()
        for n in range(0, len(a), 256)
    )


def apart(centres: dict[str, float], gap: float) -> dict[str, float]:
    """How far to lift each part, from its height: ``gap`` more for each one below it, and none
    for the middle one."""
    order = sorted(centres, key=centres.__getitem__)
    return {name: (n - (len(order) - 1) / 2) * gap for n, name in enumerate(order)}


# -- the key ----------------------------------------------------------------------------

_ORDER = ("bone", "disc", "canal", "cord", "vessel", "muscle", "organ")


def key_rows(names, tokens, language, name_of, chosen=()) -> list[tuple[str, str]]:
    """(words, a structure with that colour): one row per body system; canal, cord and what was
    chosen by name."""
    rows = {}
    for name in sorted(names, key=lambda n: (n not in chosen, _ORDER.index(part_of(n, tokens)))):
        if name in chosen or plain(name) in tokens["look"]["part"]["keys"]:
            said = name_of(name)
        else:
            said = tokens["anatomy"]["systems"][system_of(name, tokens)]["label"][language]
        rows.setdefault(said, name)
    return list(rows.items())


def in_lines(text: str, long: int = 16) -> str:
    """A name in lines of about this many letters."""
    lines = [""]
    for word in text.split():
        if lines[-1] and len(lines[-1]) + 1 + len(word) > long:
            lines.append("")
        lines[-1] = f"{lines[-1]} {word}".strip()
    return "\n".join(lines)


def in_columns(said: list[str], wide: float, size: float) -> tuple[list[list[str]], list[float], float]:
    """Phrases in rows, where each column starts from the middle of the picture, and the size of
    the letters: a little smaller if that saves them a third row, smaller still with more rows. One
    phrase alone starts at the middle."""
    if len(said) < 2:
        return [said], [0.0], size
    letter, gap = 0.52, 2.0  # a letter and the space between two columns, in sizes
    for less in (1.0, 0.92, 0.84, 1.0):
        for count in range(min(4, len(said)), 0, -1):
            rows = [said[n : n + count] for n in range(0, len(said), count)]
            widths = [
                max(len(r[c]) for r in rows if c < len(r)) * letter * size for c in range(count)
            ]
            total = sum(widths) + (count - 1) * gap * size
            if total * less <= wide:
                break
        if len(rows) <= 2:
            break
    shrink = min(less, 2.4 / len(rows))
    starts = [(sum(widths[:c]) + c * gap * size - total / 2) * shrink for c in range(count)]
    return rows, starts, size * shrink


def region_of(key: str) -> str | None:
    """cervical, thoracic, lumbar or sacral. A disc belongs to the vertebra above it."""
    if key == "sacrum":
        return "sacral"
    found = re.search(r"_([CTLS])\d", key)
    names = {"C": "cervical", "T": "thoracic", "L": "lumbar", "S": "sacral"}
    return names[found.group(1)] if found else None


def region_rows(names, tokens, language) -> list[tuple[str, str]]:
    rows = {}
    for name in names:
        region = region_of(name) if part_of(name, tokens) == "bone" else None
        if region:
            rows.setdefault(region, name)
    regions = tokens["look"]["level"]
    return [(regions[r]["label"][language], rows[r]) for r in regions if r in rows]


def level_colours(names, tokens) -> dict[str, np.ndarray]:
    """One hue per region of the spine, two steps of lightness in turn; everything else grey."""
    regions, rest = tokens["look"]["level"], marks.to_linear(marks.hex_colour("#c9ced5"))
    out = {}
    for name in names:
        region = region_of(name) if part_of(name, tokens) == "bone" else None
        pair = regions[region]["colours"] if region else None
        level = level_of(name)
        turn = int(level[1:]) % 2 if level else 0
        out[name] = marks.to_linear(marks.hex_colour(pair[turn])) if pair else rest
    return out
