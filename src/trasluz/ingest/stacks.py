"""Group images into series, and split a series into stacks that could each form one volume.

Splitting is by evidence: another orientation, another echo or phase at the same positions,
another stack number, or a parallel group shifted sideways. A gap along one line is never a
reason to split, because that is what a missing slice looks like; gate 1 stops it instead.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Hashable, Iterable
from dataclasses import dataclass, field

import numpy as np

from . import tolerances as tol
from .frames import Frame, ImageObject


@dataclass
class Series:
    images: list[ImageObject]
    stacks: list[Stack] = field(default_factory=list)


@dataclass
class Stack:
    """Frames that share an orientation, sorted along the slice normal when they have positions."""

    images: list[ImageObject]
    frames: list[Frame]
    has_geometry: bool

    @property
    def normal(self) -> np.ndarray:
        return slice_normal(self.frames[0])

    @property
    def positions(self) -> np.ndarray:
        return np.array([f.position for f in self.frames])


def slice_normal(frame: Frame) -> np.ndarray:
    n = np.cross(frame.row_dir, frame.col_dir)
    length = np.linalg.norm(n)
    return n / length if length > 0 else n


def group_series(images: Iterable[ImageObject]) -> list[Series]:
    groups: dict[Hashable, list[ImageObject]] = defaultdict(list)
    for image in images:
        groups[image.group_key].append(image)
    series = [Series(images=members) for members in groups.values()]
    # The order is fixed by the scanner's numbering, then by content, so a rerun gives the same names.
    series.sort(key=lambda s: (s.images[0].series_number, min(i.file.sha256 for i in s.images)))
    for s in series:
        s.stacks = split_series(s.images)
    return series


def split_series(images: list[ImageObject]) -> list[Stack]:
    owner = {(f.path, f.index): image for image in images for f in image.frames}
    frames = [f for image in images for f in image.frames]
    placed = [f for f in frames if _is_placed(f)]
    unplaced = [f for f in frames if not _is_placed(f)]

    groups: list[list[Frame]] = []
    for same_plane in _by_orientation(placed):
        for repeat in _by_dimension(same_plane):
            groups.extend(_by_place(repeat))
    # Reading order of the patient, not of the files: a stable, meaningful stack order.
    groups.sort(
        key=lambda g: tuple(np.round(np.mean([f.position for f in g], axis=0), 2)[::-1]),
        reverse=True,
    )

    stacks = [Stack(_owners(g, owner), g, True) for g in groups]
    if unplaced:
        stacks.append(Stack(_owners(unplaced, owner), unplaced, False))
    return stacks


def _owners(frames: list[Frame], owner: dict) -> list[ImageObject]:
    unique = {id(o): o for o in (owner[(f.path, f.index)] for f in frames)}
    return list(unique.values())


def _is_placed(f: Frame) -> bool:
    return f.position is not None and f.row_dir is not None and np.linalg.norm(slice_normal(f)) > 0


def axis_angle_deg(a: np.ndarray, b: np.ndarray) -> float:
    # atan2 keeps its precision for the very small angles that matter here; arccos does not.
    return float(np.degrees(np.arctan2(np.linalg.norm(np.cross(a, b)), np.dot(a, b))))


def orientation_difference_deg(a: Frame, b: Frame) -> float:
    return max(axis_angle_deg(a.row_dir, b.row_dir), axis_angle_deg(a.col_dir, b.col_dir))


def _by_orientation(frames: list[Frame]) -> list[list[Frame]]:
    groups: list[list[Frame]] = []
    for f in frames:
        for g in groups:
            if orientation_difference_deg(g[0], f) <= tol.ORIENTATION_DEG:
                g.append(f)
                break
        else:
            groups.append([f])
    return [_sorted(g) for g in groups]


def _sorted(frames: list[Frame]) -> list[Frame]:
    n = slice_normal(frames[0])
    return sorted(frames, key=lambda f: (float(np.dot(f.position, n)), str(f.path), f.index))


def _place_ids(frames: list[Frame]) -> list[int]:
    """A number per distinct position. ``frames`` are sorted along the normal."""
    ids: list[int] = []
    places: list[np.ndarray] = []
    for f in frames:
        for n in range(len(places) - 1, max(-1, len(places) - 64), -1):
            if np.linalg.norm(places[n] - f.position) <= tol.SAME_POSITION_MM:
                ids.append(n)
                break
        else:
            ids.append(len(places))
            places.append(f.position)
    return ids


def _by_dimension(frames: list[Frame]) -> list[list[Frame]]:
    """Separate echoes, b-values, phases or image components that repeat the same positions."""
    counts = np.bincount(_place_ids(frames))
    most = int(counts.max())
    if most == 1:
        return [frames]
    for name in dict.fromkeys(key for f in frames for key, _ in f.dimensions):
        groups = _split(frames, lambda f, name=name: dict(f.dimensions).get(name, ""))
        # A tag that takes more values than a position has repeats numbers the slices, not the repeats.
        if 1 < len(groups) <= most and all(len(g) >= len(counts) / 2 for g in groups):
            return [part for g in groups for part in _by_dimension(g)]
    return [frames]


def _split(frames: list[Frame], key: Callable[[Frame], Hashable]) -> list[list[Frame]]:
    groups: dict[Hashable, list[Frame]] = defaultdict(list)
    for f in frames:
        groups[key(f)].append(f)
    return list(groups.values())


def lateral_offsets(frames: list[Frame]) -> np.ndarray:
    """In-plane displacement of each slice from the normal line through the first one, in mm."""
    n = slice_normal(frames[0])
    d = np.array([f.position for f in frames]) - frames[0].position
    return d - np.outer(d @ n, n)


def _is_one_line(frames: list[Frame]) -> bool:
    """True if the slice origins lie on one straight line, which may be tilted."""
    if len(frames) < 3:
        return True
    p = np.array([f.position for f in frames])
    p = p - p.mean(axis=0)
    _, _, axes = np.linalg.svd(p, full_matrices=False)
    return bool(
        np.max(np.linalg.norm(p - np.outer(p @ axes[0], axes[0]), axis=1)) <= tol.POSITION_MM
    )


def _is_evenly_spaced(frames: list[Frame]) -> bool:
    if len(frames) < 3:
        return True
    p = np.array([f.position for f in frames]) @ slice_normal(frames[0])
    return bool(np.max(np.abs(p - np.linspace(p[0], p[-1], len(p)))) <= tol.POSITION_MM)


def _by_place(frames: list[Frame]) -> list[list[Frame]]:
    """Separate parallel groups: by the scanner's stack number, or by a sideways shift."""
    one_line = _is_one_line(frames)
    if one_line and _is_evenly_spaced(frames):
        return [frames]
    by_stack = _split(frames, lambda f: f.stack_id)
    if len(by_stack) > 1 and all(len(g) >= 2 and _is_one_line(g) for g in by_stack):
        return by_stack
    if one_line:
        return [frames]
    offsets = lateral_offsets(frames)
    groups: list[list[int]] = []
    for i, q in enumerate(offsets):
        for g in groups:
            if np.linalg.norm(offsets[g[0]] - q) <= tol.POSITION_MM:
                g.append(i)
                break
        else:
            groups.append([i])
    if all(len(g) >= 2 for g in groups):
        return [[frames[i] for i in g] for g in groups]
    return [frames]  # not explained by parallel groups: gate 1 reports the irregular positions
