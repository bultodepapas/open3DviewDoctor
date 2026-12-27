"""Levels of detail: the display surface with fewer triangles, each within a stated bound.

The bound is the largest distance between a level and the full display mesh of the
same structure, measured in both directions with the project's one distance
implementation. Fewer triangles cut corners, so each structure is moved outwards by
one small distance that restores its volume; what still differs by more than 1 %,
or holds too few voxel centres, counts as exceeding the bound too. A structure that exceeds it is simplified again
with a smaller tolerance; if that never fits, it keeps the finer level's triangles.

All structures are simplified together (see ``decimate``), so neighbours share the
same triangles at every level and no gap opens between them.
"""

from __future__ import annotations

import copy
from collections.abc import Sequence
from dataclasses import dataclass, replace

import numpy as np

from .build import MeshSet, SideIndex, structure_triangles
from .decimate import Decimator, SurfaceComplex
from .distance import distance_to_surface, surface_samples
from .surface import TriangleMesh
from .threads import in_threads

#: Bounds of lod1 and lod2, in effective voxels.
DEFAULT_BOUNDS = (0.5, 1.0)
#: First guess of the mean-square tolerance, as a share of the largest distance allowed.
_FIRST_SHARE = 0.4
_ATTEMPTS = 5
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
    full = _Structures(meshes.shared, list(meshes.meshes))
    normals = full.normals()
    display = {
        key: LevelMesh(m.display, m.display.point_normals(), 0.0)
        for key, m in meshes.meshes.items()
    }
    levels = [Level("lod0", 0.0, display)]
    state = Decimator(meshes.shared)
    for n, bound in enumerate(bounds_mm, start=1):
        state, cut = _simplify(state, meshes, bound)
        built = {
            key: LevelMesh(mesh, _unit(normals[key], parents), far)
            for key, (mesh, parents, far) in cut.items()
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

    def normals(self) -> dict[str, tuple[np.ndarray, np.ndarray]]:
        """Per structure: its points in the complex (sorted) and its outward area vector there."""
        p, t = self.surface.points, self.surface.triangles
        vector = np.cross(p[t[:, 1]] - p[t[:, 0]], p[t[:, 2]] - p[t[:, 0]])

        def one(number: int):
            first, second = self.groups.of(number)
            corners = np.concatenate([t[first], t[second]]).ravel()
            outward = np.repeat(np.concatenate([vector[first], -vector[second]]), 3, axis=0)
            used, at = np.unique(corners, return_inverse=True)
            total = np.stack([np.bincount(at, outward[:, c], len(used)) for c in range(3)], axis=1)
            return used, total

        built = in_threads(one, range(1, len(self.keys) + 1))
        return dict(zip(self.keys, built, strict=True))


def _unit(normals: tuple[np.ndarray, np.ndarray], parents: np.ndarray) -> np.ndarray:
    used, total = normals
    n = total[np.searchsorted(used, parents)].sum(axis=1)
    length = np.linalg.norm(n, axis=1, keepdims=True)
    return np.where(length > 1e-12, n / np.maximum(length, 1e-12), [0.0, 0.0, 1.0])


def _simplify(state: Decimator, full: MeshSet, bound: float):
    """Simplify until every structure is within ``bound`` of its full display mesh."""
    keys = list(full.meshes)
    tolerance = np.full(len(full.shared.points), _FIRST_SHARE * bound)
    volumes = _volumes_and_areas(full.shared, len(keys))[0]
    # Nearly every structure stays within bounds at a quarter of the tolerance. The first
    # attempts start from there, with far fewer triangles; the later ones from the start.
    ahead = copy.deepcopy(state)
    ahead.run(tolerance / 4)
    for attempt in range(_ATTEMPTS + 1):
        trial = copy.deepcopy(ahead if attempt < 3 else state)
        if attempt < _ATTEMPTS:
            trial.run(tolerance)
        else:  # last resort: structures that never fitted keep the finer level
            trial.run(np.where(tolerance < _FIRST_SHARE * bound, 0.0, tolerance))
        restored = _restore_volume(trial.surface(), volumes)
        cut = {
            key: (mesh, parents, largest_distance(mesh, full.meshes[key].display))
            for key, (mesh, parents) in _Structures(restored, keys).meshes().items()
        }
        change = np.abs(_volumes_and_areas(restored, len(keys))[0] / volumes - 1)
        by_number = {n: cut[key][0] for n, key in enumerate(keys, start=1)}
        miscounted = set(full.small.changed(by_number)) if full.small else set()
        over = [
            n
            for n, key in enumerate(keys, start=1)
            if cut[key][2] > bound or change[n] > _VOLUME_LIMIT or n in miscounted
        ]
        if not over:
            return trial, cut
        touched = full.shared.triangles[np.isin(full.shared.sides, over).any(axis=1)]
        tolerance[np.unique(touched)] *= 0.5
    raise RuntimeError(f"no simplification stays within {bound} mm for {[keys[n - 1] for n in over]}")


def _volumes_and_areas(surface: SurfaceComplex, count: int):
    """Per structure number (0 is the outside): volume and area; and each area vector."""
    a, b, c = (surface.points[surface.triangles[:, k]] for k in range(3))
    vector = np.cross(b - a, c - a) / 2
    flux = np.einsum("ij,ij->i", a - surface.points.mean(axis=0), vector) / 3
    size = np.sqrt(np.einsum("ij,ij->i", vector, vector))
    first, second = surface.sides.T
    volume = np.bincount(first, flux, count + 1) - np.bincount(second, flux, count + 1)
    area = np.bincount(first, size, count + 1) + np.bincount(second, size, count + 1)
    volume[0] = 1.0  # the outside has no volume of its own
    return volume, area, vector


def _restore_volume(surface: SurfaceComplex, volumes: np.ndarray) -> SurfaceComplex:
    """Move each structure's surface along its normals by one distance that restores its volume.

    Neighbours push each other's shared boundary, so this takes a few rounds.
    """
    corners, n = surface.triangles.ravel(), len(surface.points)
    for _ in range(20):
        volume, area, vector = _volumes_and_areas(surface, len(volumes) - 1)
        if np.abs(volume / volumes - 1).max() < _VOLUME_LIMIT / 10:
            break
        shift = (volumes - volume) / np.maximum(area, 1e-12)
        shift[0] = 0.0
        push = shift[surface.sides[:, 0]] - shift[surface.sides[:, 1]]
        size = np.sqrt(np.einsum("ij,ij->i", vector, vector))
        weight = np.bincount(corners, np.repeat(size, 3), n)
        total = [np.bincount(corners, np.repeat(vector[:, k] * push, 3), n) for k in range(3)]
        step = np.stack(total, axis=1) / np.maximum(weight, 1e-12)[:, None]
        surface = replace(surface, points=surface.points + step)
    return surface


def largest_distance(a: TriangleMesh, b: TriangleMesh) -> float:
    """Largest distance found from samples of either surface to the other one, in mm.

    ``b`` is the finer mesh; its longest side sets how densely ``a`` is sampled.
    """
    corners = b.points[b.triangles]
    side = float(np.linalg.norm(corners - np.roll(corners, -1, axis=1), axis=2).max())
    there = distance_to_surface(surface_samples(a, side)[0], b)
    back = distance_to_surface(b.points, a)
    return float(max(there.max(), back.max()))
