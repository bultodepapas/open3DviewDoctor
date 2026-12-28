"""Where on a part a check read its number: the place that ``measures.py`` and ``inferred.py`` keep
only the size of.

Nothing here decides or changes a number. The same functions are asked at the same sample points, so
the value at the place is the number in the verdict. Checks about a whole shape, such as a volume, have
no place; neither have those that only compare it with something else.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import ndimage

from trasluz.mesh import TriangleMesh
from trasluz.mesh.distance import distance_to_surface, surface_samples

from .evidence import Evidence
from .inferred import SAMPLE_MM
from .measures import (
    ROOM_PX,
    _to_segment,
    change_alone_mm,
    corridors,
    crossings,
    face_of,
    more_than_measured,
    past_the_ends,
    signed_change,
)
from .records import PartVerdict, Role
from .room import Room
from .rules import Reading, readings
from .rundir import RunFolder


@dataclass(frozen=True)
class Place:
    """The point where one check found its largest value."""

    check: str
    point: np.ndarray
    """LPS mm."""
    value: float
    """In the unit of the check's name."""
    limit: float | None
    """The one that decides whether the part is shown, or else whether it counts as measured."""
    over: bool
    without_a_place: tuple[str, ...] = ()
    """Checks that are further past their limit than this one and speak of the whole shape."""


#: Faults of a surface that come before every number, by the reason that the rules give.
_FAULTS = ("not_closed", "crosses_itself")


class _Finder:
    """The sample points of one part, and what each check says about them."""

    def __init__(self, run: RunFolder, key: str, role: Role, mesh: TriangleMesh):
        self.run, self.key, self.role, self.mesh = run, key, role, mesh
        self.e: Evidence = run.evidence(key)
        self.measured = run.measured(key)
        self._points: np.ndarray | None = None
        self._off: tuple[np.ndarray, np.ndarray] | None = None

    @property
    def points(self) -> np.ndarray:
        if self._points is None:
            if self.role == "inferred":
                self._points = np.concatenate(
                    [surface_samples(self.mesh, SAMPLE_MM)[0], self.mesh.points]
                )
            else:
                reach = max(2 * self.e.pixel_mm, self.e.interval_mm / 2)
                self._points = surface_samples(self.mesh, reach)[0]
        return self._points

    @property
    def off(self) -> tuple[np.ndarray, np.ndarray]:
        if self._off is None:
            self._off = self.e.distance_to_evidence(self.points)
        return self._off

    def _most(self, points: np.ndarray, size: np.ndarray, unit: float = 1.0):
        at = int(np.argmax(size))
        return points[at], float(size[at]) / unit

    def _where_moved(self, points: np.ndarray, excess: np.ndarray):
        """As ``measures._new``: a departure counts by what the measured surface did not have."""
        top, at, order = -1.0, 0, np.argsort(excess)[::-1]
        for start in range(0, len(order), 4000):
            some = order[start : start + 4000]
            if excess[some[0]] <= top:
                break
            moved = np.minimum(excess[some], distance_to_surface(points[some], self.measured))
            if moved.max() > top:
                top, at = float(moved.max()), int(some[moved.argmax()])
        return points[at], top / self.e.pixel_mm

    # -- a whole surface --------------------------------------------------------

    def added_max_px(self):
        return self._most(self.points, self.off[0], self.e.pixel_mm)

    def removed_max_px(self):
        return self._most(self.points, self.off[1], self.e.pixel_mm)

    def _changed(self, side: int):
        """As ``measures._departures``: only places that depart further than the measured surface."""
        excess, px = self.off[side], self.e.pixel_mm
        far = np.flatnonzero(excess > ROOM_PX * px)
        if not len(far):
            return None
        more = more_than_measured(self.points[far], excess[far], self.measured, self.e, side)
        return self._most(self.points[far], np.where(more > ROOM_PX * px, excess[far], 0.0), px)

    def added_changed_px(self):
        return self._changed(0)

    def removed_changed_px(self):
        return self._changed(1)

    def added_beyond_gaps_px(self):
        added, ways = self.off[0], corridors(self.e)
        if added.max() > self.e.pixel_mm and ways:
            excess = [
                np.maximum(_to_segment(self.points, w.start, w.stop) - w.radius, 0) for w in ways
            ]
            added = np.minimum(added, np.min(excess, axis=0))
        return self._most(self.points, added, self.e.pixel_mm)

    def _new(self, side: int):
        excess = self.off[side]
        far = np.flatnonzero(excess > 0)
        if not len(far):
            return None
        more = more_than_measured(self.points[far], excess[far], self.measured, self.e, side)
        return self._most(self.points[far], more, self.e.pixel_mm)

    def added_new_px(self):
        return self._new(0)

    def removed_new_px(self):
        return self._new(1)

    def voxel_depth_max_px(self):
        e = self.e
        lost = np.argwhere(e.mask.data & ~e.filled_voxels(self.mesh))
        if not len(lost):
            return None
        depth = np.minimum(e.outline[tuple(lost.T)], 1e3)
        return self._most(e.mask.index_to_patient(lost), depth, e.pixel_mm)

    def outline_new_px(self):
        _, _, d, middle = self.e.sections(self.mesh)
        return self._where_moved(middle, np.abs(d)) if len(d) else None

    def change_max_mm(self):
        ends = []
        for source, other in ((self.mesh, self.measured), (self.measured, self.mesh)):
            points, _ = surface_samples(source, max(2 * self.e.pixel_mm, self.e.interval_mm / 2))
            ends.append(self._most(points, distance_to_surface(points, other)))
        return max(ends, key=lambda x: x[1])

    def change_alone_px(self):
        alone, at = change_alone_mm(
            self.points, signed_change(self.points, self.measured), self.e
        )
        return self.points[at], alone / self.e.pixel_mm

    # -- the same, where the hidden slices decide between the slices

    def outline_max_px(self):
        _, _, d, middle = self.e.sections(self.mesh)
        return self._most(middle, np.abs(d), self.e.pixel_mm) if len(d) else None

    def _past_the_ends(self, size: np.ndarray):
        end = past_the_ends(self.points, self.e)
        return self._most(self.points, np.where(end, size, 0.0), self.e.pixel_mm) if end.any() else None

    def ends_added_px(self):
        return self._past_the_ends(self.off[0])

    def ends_removed_px(self):
        return self._past_the_ends(self.off[1])

    def ends_alone_px(self):
        end = past_the_ends(self.points, self.e)
        if not end.any():
            return None
        change = np.where(end, signed_change(self.points, self.measured), 0.0)
        alone, at = change_alone_mm(self.points, change, self.e)
        return self.points[at], alone / self.e.pixel_mm

    # -- a part beyond the scan, or in a gap ----------------------------------------

    def _beyond(self) -> np.ndarray:
        index = self.e.mask.patient_to_index(self.points)
        first, last = self.e.scan_ends
        low = index[:, 2].mean() < (first + last) / 2
        away = first - 0.5 - index[:, 2] if low else index[:, 2] - last - 0.5
        return away * self.e.mask.spacing[2]

    def inside_scan_mm(self):
        return self._most(self.points, np.maximum(-self._beyond(), 0))

    def length_mm(self):
        return self._most(self.points, np.maximum(self._beyond(), 0))

    def outside_face_px(self):
        first, last = self.e.scan_ends
        index = self.e.mask.patient_to_index(self.points)
        edge = first if index[:, 2].mean() < (first + last) / 2 else last
        d = self.e.on_slice(index, np.full(len(index), edge))
        return self._most(self.points, np.maximum(-d, 0), self.e.pixel_mm)

    def face_off_px(self):
        there, k = face_of(self.mesh, self.e)
        differs = np.argwhere(there != self.e.mask.data[:, :, k])
        if not len(differs):
            return None
        off = np.abs(self.e.outline[:, :, k][tuple(differs.T)])
        at = np.column_stack([differs, np.full(len(differs), k)])
        return self._most(self.e.mask.index_to_patient(at), off, self.e.pixel_mm)

    def _way(self):
        ways = corridors(self.e)
        if not ways:
            return None
        excess = np.stack([_to_segment(self.points, w.start, w.stop) - w.radius for w in ways])
        n = int(excess.max(axis=1).argmin())
        return ways[n], excess[n]

    def stray_max_px(self):
        if (found := self._way()) is None:
            return None
        stray = np.minimum(np.maximum(found[1], 0), self.off[0])
        return self._most(self.points, stray, self.e.pixel_mm)

    def reach_mm(self):
        if self.role == "inferred":
            away = signed_change(self.points, self.measured)
            return self._most(self.points, np.maximum(away, 0))
        if (found := self._way()) is None:
            return None
        ends = [
            (end, float(np.linalg.norm(self.points - end, axis=1).min()))
            for end in (found[0].start, found[0].stop)
        ]
        return max(ends, key=lambda x: x[1])

    def gap_mm(self):
        if (found := self._way()) is None:
            return None
        way = found[0]
        return (way.start + way.stop) / 2, float(np.linalg.norm(way.stop - way.start))

    # -- an inferred part --------------------------------------------------------------

    def gap_to_own_mm(self):
        away = signed_change(self.points, self.measured)
        at = int(away.argmin())
        return self.points[at], float(max(away[at], 0))

    def into_own_mm(self):
        away = signed_change(self.points, self.measured)
        return self._most(self.points, np.maximum(-away, 0))

    def _room(self) -> Room:
        return Room.of(self.run.labels, self.run.structure(self.key).label, self.run.slice_axis)

    def into_other_px(self):
        room = self._room()
        index = room.labels.patient_to_index(self.points)
        free = ndimage.map_coordinates(room.free_mm(), index.T, order=1, mode="nearest")
        return self._most(self.points, np.maximum(-free, 0), self.e.pixel_mm)

    def outside_images_mm(self):
        grid = self._room().labels
        index = grid.patient_to_index(self.points)
        beyond = np.maximum(-0.5 - index, index - (np.array(grid.shape) - 0.5)) * grid.spacing
        return self._most(self.points, np.maximum(beyond.max(axis=1), 0))

    # -- faults of the surface itself -----------------------------------------------

    def not_closed(self):
        t = self.mesh.triangles
        edges = np.sort(np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]]), axis=1)
        pairs, count = np.unique(edges, axis=0, return_counts=True)
        open_ = pairs[count != 2]
        if not len(open_):
            return None
        middle = self.mesh.points[open_].mean(axis=1)
        nearest = int(np.linalg.norm(middle - np.median(middle, axis=0), axis=1).argmin())
        return middle[nearest], float(len(open_))

    def crosses_itself(self):
        hit = crossings(self.mesh)
        if hit is None or not hit.any():
            return None
        middle = self.mesh.points[self.mesh.triangles[hit]].mean(axis=1)
        nearest = int(np.linalg.norm(middle - np.median(middle, axis=0), axis=1).argmin())
        return middle[nearest], float(hit.sum())


#: Every check whose place can be found.
PLACED: tuple[str, ...] = tuple(
    n for n, f in vars(_Finder).items()
    if callable(f) and not n.startswith("_") and n not in _FAULTS
)  # fmt: skip


def worst_place(
    run: RunFolder, role: Role, mesh: TriangleMesh, verdict: PartVerdict, check: str | None = None
) -> Place | None:
    """Where the check that is furthest past its limit, or closest to it, found its largest value.
    With ``check``: where that one did. None: no check of this part has a place."""
    find = _Finder(run, verdict.key, role, mesh)
    if check is None:
        for fault in _FAULTS:
            if fault in verdict.reasons and (found := getattr(find, fault)()) is not None:
                return Place(fault, found[0], found[1], None, True)
    passed_over, known = [], [r for r in readings(verdict) if r.value is not None]

    def refuses(r: Reading) -> float:
        """What keeps the part from being shown comes before what keeps it from counting as measured."""
        return abs(r.value) / r.show if r.show and abs(r.value) > r.show else 0.0

    def unplaced(r: Reading) -> bool:
        """An inferred part that is refused for what it looks like: then its far end says most."""
        return role == "inferred" and r.number != "reach_mm" and not any(
            refuses(x) and x.number in PLACED for x in known
        )  # fmt: skip

    for r in sorted(known, key=lambda r: (-refuses(r), r.number in PLACED and unplaced(r))):
        if check not in (None, r.number):
            continue
        found = getattr(find, r.number)() if r.number in PLACED else None
        over = r.used is None or r.used > 1
        if found is None:
            passed_over += [r.number] if over else []
            continue
        limit = r.show if refuses(r) or r.keep is None else r.keep
        return Place(r.number, np.asarray(found[0], float), found[1], limit, over, tuple(passed_over))
    return None


__all__ = ["PLACED", "Place", "worst_place"]
