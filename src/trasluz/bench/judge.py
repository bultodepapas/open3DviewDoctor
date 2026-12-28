"""How a series that had no part in a surface judges it: on its own slices, slice by slice.

The surface is cut exactly where the series was taken. Every millimetre of the cut counts the same,
however many triangles it has. Along the cut the image is read across the line, 4 mm either way (a
*profile*), and a function decides for every profile whether the line lies where it should
(``Judge``). That function is the only part that has an opinion about images; it can be exchanged.

What counts is the slice. The points of one slice stand or fall together: they share its position,
its noise and what lies beside the structure. So a slice gives one number, two surfaces are compared
slice by slice, on the slices that both of them reach, and the spread is that of the slices.

None of this says whose edge was found. See docs/bench.md.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass

import numpy as np
from scipy import ndimage, stats
from scipy.spatial import cKDTree

from trasluz.mesh import TriangleMesh
from trasluz.simulate.section import contours, resampled
from trasluz.verify.image_edges import (
    AROUND_MM,
    DISPLACED_MM,
    MIN_STRENGTH,
    TOLERANCE_MM,
    WINDOW_MM,
)

from .case import View

#: How far from the line a profile reads the image, in mm.
REACH_MM = WINDOW_MM + DISPLACED_MM
#: A slice with less of the cut than this says nothing, and nor do fewer slices than this.
MIN_LENGTH_MM, MIN_SLICES = 10.0, 3
#: Shares of a cut closer than this are not told apart (as in ``verify.image_edges``).
MARGIN = 0.02


@dataclass(frozen=True)
class Profiles:
    """The image across one cut of a surface. One row per place on the line."""

    t: np.ndarray
    """(m,) mm from the line, negative inside the structure, evenly spaced; 0 is among them."""
    values: np.ndarray
    """(n, m + 1) the image half a step before the first ``t``, between them, and after the last."""
    spots: np.ndarray
    """(n, 2) where on the slice, in mm."""
    outward: np.ndarray
    """(n, 2) unit vector on the slice, out of the structure."""
    length_mm: np.ndarray
    """(n,) how much of the line a row stands for."""
    pixel_mm: float

    @property
    def slope(self) -> np.ndarray:
        """(n, m) change of the image per mm going outwards, at every ``t``."""
        return np.diff(self.values, axis=1) / (self.t[1] - self.t[0])


@dataclass(frozen=True)
class Reading:
    """What a judge says of every profile. What counts is ``here`` less ``aside``."""

    here: np.ndarray
    aside: np.ndarray
    """The same question for the line pushed aside: what is met by chance."""
    offset_mm: np.ndarray | None = None
    """From the line to what the judge looked for; nan where it found nothing."""


@dataclass(frozen=True)
class Judge:
    """``read`` sees all profiles of one slice at once, so it may use their surroundings, or what
    the image shows inside and outside the whole cut. It never sees another slice."""

    name: str
    read: Callable[[Profiles], Reading]
    margin: float = MARGIN
    """Differences of ``here - aside`` below this do not count."""


def _around(spots: np.ndarray, radius: float, values: list[np.ndarray], weight: np.ndarray) -> list[np.ndarray]:
    """Weighted mean of each value over the places within ``radius``."""
    tree = cKDTree(spots)
    pairs = tree.query_pairs(radius, output_type="ndarray")
    n = len(spots)
    a = np.concatenate([np.arange(n), pairs[:, 0], pairs[:, 1]])
    b = np.concatenate([np.arange(n), pairs[:, 1], pairs[:, 0]])
    total = np.bincount(a, weight[b], n)
    return [np.bincount(a, weight[b] * v[b], n) / total for v in values]


def neighbourhood_edge(p: Profiles) -> Reading:
    """As ``verify.image_edges``: the line lies on the steepest place within 2.5 mm, in the
    direction (brighter or darker outside) that the surroundings of the line show, if that place is
    at least half as steep as is usual there."""
    slope, t = p.slope, p.t
    close = np.abs(t) <= 0.75 + 1e-6
    mean, square = _around(
        p.spots, 0.75 * AROUND_MM, [slope[:, close].mean(1), (slope[:, close] ** 2).mean(1)], p.length_mm
    )
    strength = np.sign(mean)[:, None] * slope / np.maximum(np.sqrt(square), 1e-9)[:, None]
    tolerance, rows = max(TOLERANCE_MM, p.pixel_mm), np.arange(len(slope))

    def share(moved: float) -> tuple[np.ndarray, np.ndarray]:
        window = np.abs(t - moved) <= WINDOW_MM + 1e-6
        part, at = strength[:, window], t[window] - moved
        found = part.argmax(1)
        off = np.where(part[rows, found] >= MIN_STRENGTH, np.abs(at[found]), np.nan)
        return (off <= tolerance + 1e-6).astype(float), off

    here, off = share(0.0)
    aside = (share(-DISPLACED_MM)[0] + share(DISPLACED_MM)[0]) / 2
    return Reading(here, aside, off)


NEIGHBOURHOOD_EDGE = Judge("neighbourhood_edge", neighbourhood_edge)


@dataclass(frozen=True)
class SliceScore:
    length_mm: float
    """Of the cut, where the image could be read."""
    here: float
    aside: float
    offset_mm: float | None

    @property
    def net(self) -> float:
        return self.here - self.aside


BySlice = dict[int, SliceScore]
"""By slice number, from 1."""


def read_slices(
    view: View,
    mesh: TriangleMesh,
    matrix: np.ndarray,
    judge: Judge = NEIGHBOURHOOD_EDGE,
    *,
    half: int | None = None,
    only: Callable[[np.ndarray], np.ndarray] | None = None,
    height: float = 0.0,
) -> BySlice:
    """One score for every slice of ``view`` that the mesh reaches.

    ``matrix``: 4x4, from the mesh's LPS mm to those of the series. ``half``: only the slices whose
    index (from 0) is even (0) or odd (1). ``only``: which of some points, in the mesh's own LPS mm,
    take part. ``height``: cut that many slice intervals above the middle of each slice
    and read the same picture.
    """
    if not len(mesh.triangles):
        return {}
    there = TriangleMesh(mesh.points @ matrix[:3, :3].T + matrix[:3, 3], mesh.triangles)
    level = view.image.patient_to_index(there.points)[:, view.axis] - height
    corners = level[there.triangles]
    foot, head = corners.min(axis=1) - 1e-3, corners.max(axis=1) + 1e-3
    first = max(int(np.ceil(level.min())), 0)
    last = min(int(np.floor(level.max())), view.image.shape[view.axis] - 1)
    step = min(view.pixel_mm / 2, 0.25)
    half_way = int(np.ceil(REACH_MM / step))
    t = np.arange(-half_way, half_way + 1) * step
    at = np.append(t - step / 2, t[-1] + step / 2)
    out: BySlice = {}
    for n in range(first, last + 1):
        if half is not None and n % 2 != half:
            continue
        used, at_slice = np.unique(there.triangles[(foot <= n) & (n <= head)], return_inverse=True)
        if not len(used):
            continue
        piece = TriangleMesh(there.points[used], at_slice.reshape(-1, 3))
        plane = view.plane(n)
        hand = np.sign(np.linalg.det(plane.to_mm[:3, :3]))
        spots, normals, lengths = [], [], []
        for line in contours(piece, plane, height):
            s, away = resampled(line, plane.pitch, step)
            if len(s):
                spots.append(s)
                normals.append(hand * away)
                lengths.append(np.full(len(s), _length(line * plane.pitch) / len(s)))
        if not spots:
            continue
        s, away, length = np.concatenate(spots), np.concatenate(normals), np.concatenate(lengths)
        # A profile that leaves the picture would read the border's own value instead.
        room = np.abs(away / plane.pitch) * at[-1]
        keep = ((s >= room) & (s <= np.array(plane.image.shape) - 1 - room)).all(1)
        if only is not None and keep.any():
            home = np.linalg.inv(matrix)
            keep[keep] = only(plane.place(s[keep], height) @ home[:3, :3].T + home[:3, 3])
        s, away, length = s[keep], away[keep], length[keep]
        if length.sum() < MIN_LENGTH_MM:
            continue
        spot = s[:, None, :] + at[None, :, None] * (away / plane.pitch)[:, None, :]
        values = ndimage.map_coordinates(plane.image, np.moveaxis(spot, 2, 0), order=1, output=np.float32)
        got = judge.read(Profiles(t, values, s * plane.pitch, away, length, view.pixel_mm))
        off = got.offset_mm
        out[n + 1] = SliceScore(
            float(length.sum()),
            float(np.average(got.here, weights=length)),
            float(np.average(got.aside, weights=length)),
            float(np.nanmedian(off)) if off is not None and np.isfinite(off).any() else None,
        )
    return out


def _length(mm: np.ndarray) -> float:
    return float(np.linalg.norm(np.diff(mm, axis=0), axis=1).sum())


def mean_and_spread(values: np.ndarray, weights: np.ndarray) -> tuple[float, float | None]:
    """The weighted mean over slices and its standard error, from how much the slices differ.
    None: too few slices to know."""
    mean, n = float(np.average(values, weights=weights)), len(values)
    if n < MIN_SLICES:
        return mean, None
    share = weights / weights.sum()
    return mean, float(np.sqrt(n / (n - 1) * np.sum((share * (values - mean)) ** 2)))


@dataclass(frozen=True)
class Comparison:
    """Two surfaces before one judge, on the slices that both reach."""

    slices: int
    net: float
    net_of_the_other: float
    difference: float
    spread: float | None
    """Standard error of ``difference``, from its scatter over the slices."""
    counts_from: float | None
    """The margin, or the spread times Student's factor for 95 % (12 slices: 2.2; 3: 4.3)."""
    length_lost_pct: tuple[float, float]
    """How much of the cut of the one and of the other lies on slices that only one of them reaches."""
    slices_of_one_only: tuple[int, ...]

    @property
    def says(self) -> str:
        if self.counts_from is None:
            return "too_little_to_judge"
        if abs(self.difference) < self.counts_from:
            return "no_difference"
        return "better" if self.difference > 0 else "worse"


def compare(mine: Mapping[int, SliceScore], other: Mapping[int, SliceScore], margin: float = MARGIN) -> Comparison | None:
    """None: no slice that both reach."""
    both = sorted(set(mine) & set(other))
    if not both:
        return None
    a, b = np.array([mine[n].net for n in both]), np.array([other[n].net for n in both])
    # One weight per slice for both, or a surface could win by being short where it is worse.
    weight = np.array([(mine[n].length_mm + other[n].length_mm) / 2 for n in both])
    difference, spread = mean_and_spread(a - b, weight)
    lost = tuple(
        100 * (1 - sum(x[n].length_mm for n in both) / sum(s.length_mm for s in x.values())) for x in (mine, other)
    )
    return Comparison(
        slices=len(both),
        net=float(np.average(a, weights=weight)),
        net_of_the_other=float(np.average(b, weights=weight)),
        difference=difference,
        spread=spread,
        counts_from=None if spread is None else max(margin, float(stats.t.ppf(0.975, len(both) - 1)) * spread),
        length_lost_pct=lost,
        slices_of_one_only=tuple(sorted(set(mine) ^ set(other))),
    )
