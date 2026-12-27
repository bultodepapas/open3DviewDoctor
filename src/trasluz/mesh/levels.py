"""Levels of detail: the display surface with fewer triangles, each within a stated bound.

The bound is the largest distance between a level and the full display mesh of the
same structure, measured in both directions with the project's one distance
implementation. Fewer triangles cut corners, so each structure is moved outwards by
one small distance that restores its volume; what still differs by more than 1 %,
or holds too few voxel centres, counts as exceeding the bound too.

Each level is simplified once, with a tolerance that is too large in a few places. There
the last steps are taken back until the surface fits; the rest of the surface keeps its
triangles. A structure that never fits keeps the finer level's triangles.

All structures are simplified together (see ``decimate``), so neighbours share the
same triangles at every level and no gap opens between them.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace

import numpy as np
from scipy.spatial import cKDTree

from .build import MeshSet, SideIndex, structure_triangles
from .decimate import Decimator, SurfaceComplex, hash_numbers
from .distance import LargestDistance
from .surface import TriangleMesh
from .threads import in_threads, worker_count

#: Bounds of lod1 and lod2, in effective voxels.
DEFAULT_BOUNDS = (0.5, 1.0)
#: First guess of the mean-square tolerance, as a share of the largest distance allowed.
_FIRST_SHARE = 0.4
#: How far around a place that is too far away the tolerance is halved, in effective voxels,
#: attempt after attempt. What still does not fit after these keeps the finer level's triangles.
_REACH = (2.0, 2.0, 4.0, 8.0, 16.0)
#: Largest change of a structure's volume against its full display mesh.
_VOLUME_LIMIT = 0.01


@dataclass(frozen=True)
class LevelMesh:
    """One structure at one level. ``normals`` are those of the full display mesh."""

    mesh: TriangleMesh
    normals: np.ndarray
    max_from_display_mm: float


@dataclass(frozen=True)
class Level:
    name: str
    bound_mm: float
    """Largest distance allowed between this level and the full display mesh."""
    meshes: dict[str, LevelMesh]

    @property
    def n_triangles(self) -> int:
        return sum(len(m.mesh.triangles) for m in self.meshes.values())


def build_levels(meshes: MeshSet, bounds_mm: Sequence[float] | None = None) -> list[Level]:
    """``lod0`` (the display meshes as they are) and one coarser level per bound, in order.

    The default bounds are half and one effective voxel (its shortest side). Smoothing
    uses up to about 0.8 of a voxel, so a level stays within the 2 voxels of gate 5.
    """
    if meshes.shared is None:
        raise ValueError("levels need the mesh set as build_meshes returned it, not one from disk")
    if bounds_mm is None:
        bounds_mm = [share * meshes.effective_voxel_mm for share in DEFAULT_BOUNDS]
    if any(b <= 0 for b in bounds_mm) or list(bounds_mm) != sorted(bounds_mm):
        raise ValueError(f"the bounds must be positive and increasing; got {list(bounds_mm)}")
    display = {
        key: LevelMesh(m.display, m.display.point_normals(), 0.0)
        for key, m in meshes.meshes.items()
    }
    simplifier = _Simplifier(meshes)
    cuts = [simplifier.cut(bound) for bound in bounds_mm]
    normals = simplifier.full.normals([cut.parents for cut in cuts])
    levels = [Level("lod0", 0.0, display)]
    for n, (bound, cut) in enumerate(zip(bounds_mm, cuts, strict=True), start=1):
        built = {
            key: LevelMesh(mesh, _unit(normals[key], cut.parents[key]), cut.gaps_mm[key])
            for key, mesh in cut.meshes.items()
        }
        levels.append(Level(f"lod{n}", float(bound), built))
    return levels


class _Structures:
    """The structures of a surface complex by key."""

    def __init__(self, surface: SurfaceComplex, keys: list[str]) -> None:
        self.surface, self.keys = surface, keys
        self.groups = SideIndex(surface.sides, len(keys))

    def meshes(self) -> dict[str, tuple[TriangleMesh, np.ndarray]]:
        def one(number: int):
            triangles, parents = structure_triangles(self.surface, self.groups, number)
            points = self.surface.points[parents].mean(axis=1)
            return TriangleMesh(points, triangles), parents

        built = in_threads(one, range(1, len(self.keys) + 1))
        return dict(zip(self.keys, built, strict=True))

    def has_point(self, number: int) -> np.ndarray:
        """Which points lie on the surface of one structure. Boolean, one per point."""
        on = np.zeros(len(self.surface.points), dtype=bool)
        for rows in self.groups.of(number):
            on[self.surface.triangles.take(rows, axis=0)] = True
        return on

    def normals(
        self, wanted: Sequence[dict[str, np.ndarray]]
    ) -> dict[str, tuple[np.ndarray, np.ndarray]]:
        """Per structure: its ``wanted`` points (sorted), and its outward area vector there."""
        p, t = self.surface.points, self.surface.triangles

        def one(item: tuple[int, str]):
            number, key = item
            used = np.unique(np.concatenate([w[key].ravel() for w in wanted]))
            place = np.full(len(p), -1, dtype=np.int32)
            place[used] = np.arange(len(used))
            total = np.zeros((len(used), 3))
            for rows, sign in zip(self.groups.of(number), (1.0, -1.0), strict=True):
                corners = t.take(rows, axis=0)
                at = place.take(corners)
                near = (at >= 0).any(axis=1)
                corners, at = corners[near], at[near]
                a, b, c = (p.take(corners[:, k], axis=0) for k in range(3))
                vector = sign * np.cross(b - a, c - a)
                for k in range(3):
                    here = at[:, k] >= 0
                    for axis in range(3):
                        total[:, axis] += np.bincount(at[here, k], vector[here, axis], len(used))
            return used, total

        built = in_threads(one, enumerate(self.keys, start=1))
        return dict(zip(self.keys, built, strict=True))


def _unit(normals: tuple[np.ndarray, np.ndarray], parents: np.ndarray) -> np.ndarray:
    used, total = normals
    n = total[np.searchsorted(used, parents)].sum(axis=1)
    length = np.linalg.norm(n, axis=1, keepdims=True)
    return np.where(length > 1e-12, n / np.maximum(length, 1e-12), [0.0, 0.0, 1.0])


@dataclass(frozen=True)
class _Cut:
    """All structures at one level, by key."""

    meshes: dict[str, TriangleMesh]
    parents: dict[str, np.ndarray]
    gaps_mm: dict[str, float]


class _Simplifier:
    """Makes one level after another, each from the triangles of the one before."""

    def __init__(self, meshes: MeshSet) -> None:
        self.keys = list(meshes.meshes)
        # Row by row in memory: ``take`` copies the whole of any other array first.
        shared = replace(
            meshes.shared,
            points=np.ascontiguousarray(meshes.shared.points),
            triangles=np.ascontiguousarray(meshes.shared.triangles),
        )
        self.full = _Structures(shared, self.keys)
        self._small = meshes.small
        self._centre = shared.points.mean(axis=0)
        self._volumes = self._measure(shared)[0]
        self._where = cKDTree(shared.points)
        self._voxel = meshes.effective_voxel_mm
        self._state = Decimator(shared)
        self._gaps = {key: LargestDistance(m.display) for key, m in meshes.meshes.items()}

    def cut(self, bound: float) -> _Cut:
        """Simplify until every structure is within ``bound`` of its full display mesh.

        What went too far is taken back in the places where it did, and nothing else
        changes. This ends: in the worst case every structure keeps the finer level's
        triangles, which are within that level's smaller bound.
        """
        tolerance = np.full(len(self.full.surface.points), _FIRST_SHARE * bound)
        self._state.run(tolerance)
        for attempt in range(len(_REACH) + len(self.keys) + 1):
            if attempt:
                self._state.undo(tolerance)
            restored = self._restore_volume(self._state.surface())
            built = _Structures(restored, self.keys).meshes()
            gaps = {
                key: self._gaps[key].measure(mesh, _names(mesh, parents), bound)
                for key, (mesh, parents) in built.items()
            }
            by_number = {n: built[key][0] for n, key in enumerate(self.keys, start=1)}
            change = np.abs(self._measure(restored)[0] / self._volumes - 1)
            wrong = {n for n in by_number if change[n] > _VOLUME_LIMIT}
            if self._small:
                wrong |= set(self._small.changed(by_number))
            far = {n for n, key in enumerate(self.keys, start=1) if gaps[key].mm > bound}
            if not wrong | far:
                return _Cut(
                    {key: mesh for key, (mesh, _) in built.items()},
                    {key: parents for key, (_, parents) in built.items()},
                    {key: gap.mm for key, gap in gaps.items()},
                )
            for n in sorted(wrong | far):
                if attempt >= len(_REACH):  # last resort: it keeps the finer level's triangles
                    tolerance[self.full.has_point(n)] = 0.0
                elif n in wrong:
                    tolerance[self.full.has_point(n)] *= 0.5
                else:
                    reach = self._voxel * _REACH[attempt]
                    tolerance[self._around(gaps[self.keys[n - 1]].places, reach, n)] *= 0.5
        names = [self.keys[n - 1] for n in sorted(wrong | far)]
        raise RuntimeError(f"no simplification stays within {bound} mm for {names}")

    def _around(self, places: np.ndarray, reach: float, number: int) -> np.ndarray:
        """The points of one structure's surface near some places."""
        found = self._where.query_ball_point(places, reach, workers=worker_count())
        near = np.unique(np.concatenate(found).astype(np.int64))
        return near[self.full.has_point(number)[near]]

    def _measure(self, surface: SurfaceComplex):
        """Per structure number (0 is the outside): volume and area; and each area vector."""
        count = len(self.keys) + 1
        a, b, c = (surface.points.take(surface.triangles[:, k], axis=0) for k in range(3))
        vector = np.cross(b - a, c - a) / 2
        flux = np.einsum("ij,ij->i", a - self._centre, vector) / 3
        size = np.sqrt(np.einsum("ij,ij->i", vector, vector))
        first, second = surface.sides.T
        volume = np.bincount(first, flux, count) - np.bincount(second, flux, count)
        area = np.bincount(first, size, count) + np.bincount(second, size, count)
        volume[0] = 1.0  # the outside has no volume of its own
        return volume, area, vector

    def _restore_volume(self, surface: SurfaceComplex) -> SurfaceComplex:
        """Move each structure's surface along its normals by one distance that restores its volume.

        Neighbours push each other's shared boundary, so this takes a few rounds. A
        structure whose volume is right is left alone.
        """
        used = np.zeros(len(surface.points), dtype=bool)
        used[surface.triangles] = True
        n = int(np.count_nonzero(used))
        part = replace(
            surface,
            points=surface.points[used],
            triangles=(np.cumsum(used) - 1).take(surface.triangles),
        )
        corners = part.triangles.ravel()
        for _ in range(20):
            volume, area, vector = self._measure(part)
            off = np.abs(volume / self._volumes - 1) >= _VOLUME_LIMIT / 10
            off[0] = False
            if not off.any():
                break
            shift = np.where(off, (self._volumes - volume) / np.maximum(area, 1e-12), 0.0)
            push = shift[part.sides[:, 0]] - shift[part.sides[:, 1]]
            size = np.sqrt(np.einsum("ij,ij->i", vector, vector))
            weight = np.bincount(corners, np.repeat(size, 3), n)
            total = [np.bincount(corners, np.repeat(vector[:, k] * push, 3), n) for k in range(3)]
            step = np.stack(total, axis=1) / np.maximum(weight, 1e-12)[:, None]
            part = replace(part, points=part.points + step)
        points = surface.points.copy()
        points[used] = part.points
        return replace(surface, points=points)


def _names(mesh: TriangleMesh, parents: np.ndarray) -> np.ndarray:
    """A number per triangle that stays the same while its corners are the same points."""
    a, b, c = hash_numbers(parents[:, 0] + (parents[:, 1] << 32))[mesh.triangles].T
    return hash_numbers(hash_numbers(a) + b) + c
