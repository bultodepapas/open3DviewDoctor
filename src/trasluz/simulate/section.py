"""The model cut at the plane of an original slice."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import ndimage

from trasluz.core.volume import Volume
from trasluz.mesh import TriangleMesh
from trasluz.mesh.voxelise import revoxelise


@dataclass(frozen=True)
class Plane:
    """One slice of a series. ``to_mm`` takes (row, column, height in slices, 1) to LPS mm."""

    image: np.ndarray
    to_mm: np.ndarray
    thickness_mm: float

    @property
    def pitch(self) -> np.ndarray:
        """Size of a pixel in mm, along rows' and columns' index."""
        return np.linalg.norm(self.to_mm[:3, :2], axis=0)

    @property
    def interval_mm(self) -> float:
        return float(np.linalg.norm(self.to_mm[:3, 2]))

    def to_plane(self, points: np.ndarray) -> np.ndarray:
        back = np.linalg.inv(self.to_mm)
        return points @ back[:3, :3].T + back[:3, 3]

    def place(self, spots: np.ndarray, height: float = 0.0) -> np.ndarray:
        """LPS mm of positions (row, column) on the plane."""
        full = np.column_stack([spots, np.full(len(spots), height)])
        return full @ self.to_mm[:3, :3].T + self.to_mm[:3, 3]

    @property
    def index(self) -> np.ndarray:
        return np.linalg.inv(self.to_mm)


def plane_of(
    volume: Volume, axis: int, number: int, thickness_mm: float | None = None
) -> Plane:
    """Slice ``number`` (from 0) along an index axis. Without a thickness: the slice interval."""
    if not 0 <= number < volume.shape[axis]:
        raise IndexError(f"the series has {volume.shape[axis]} slices")
    order = [a for a in range(3) if a != axis] + [axis]
    to_mm = volume.affine[:, [*order, 3]].copy()
    to_mm[:3, 3] = volume.index_to_patient(np.eye(3)[axis] * number)
    image = np.take(volume.data, number, axis=axis)
    return Plane(image, to_mm, float(thickness_mm or np.linalg.norm(to_mm[:3, 2])))


def contours(mesh: TriangleMesh, plane: Plane, height: float = 0.0) -> list[np.ndarray]:
    """The closed lines in which the mesh cuts the plane, as (row, column), first point repeated.

    ``height`` moves the cut along the slice normal, in slice intervals. Seen from the top of the
    plane's own axes, the solid lies on one constant side of the line; ``outward`` says which.
    """
    p = plane.to_plane(mesh.points)
    z = p[:, 2] - height + 1.7e-7  # a point exactly on the plane would make the cut ambiguous
    above = z > 0
    t = mesh.triangles
    side = above[t]
    cut = np.flatnonzero(side.any(axis=1) & ~side.all(axis=1))
    if not len(cut):
        return []
    n = len(mesh.points)
    start = np.empty(len(cut), dtype=np.int64)
    end = np.empty(len(cut), dtype=np.int64)
    # Every cut triangle is left through one edge that goes up and one that goes down.
    for a, b in ((0, 1), (1, 2), (2, 0)):
        first, second = t[cut, a], t[cut, b]
        key = np.minimum(first, second) * n + np.maximum(first, second)
        up = ~above[first] & above[second]
        down = above[first] & ~above[second]
        start[up], end[down] = key[up], key[down]
    names, at = np.unique(np.concatenate([start, end]), return_inverse=True)
    low, high = names // n, names % n
    w = z[low] / (z[low] - z[high])
    spots = p[low, :2] + w[:, None] * (p[high, :2] - p[low, :2])
    after = np.full(len(names), -1)
    after[at[: len(cut)]] = at[len(cut) :]
    left, lines = np.ones(len(names), dtype=bool), []
    for first in range(len(names)):
        if not left[first]:
            continue
        line, k = [first], after[first]
        left[first] = False
        while k >= 0 and left[k]:
            left[k] = False
            line.append(k)
            k = after[k]
        lines.append(spots[[*line, first]])
    return [line for line in lines if len(line) > 3]


def resampled(line: np.ndarray, pitch: np.ndarray, step_mm: float) -> tuple[np.ndarray, np.ndarray]:
    """Evenly spaced points on a closed line and the unit normals there, in mm along (row, column).

    The normals point to the left of the direction of travel; see ``outward``.
    """
    mm = line * pitch
    length = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(mm, axis=0), axis=1))])
    if length[-1] < 1e-9:
        return np.zeros((0, 2)), np.zeros((0, 2))
    count = max(int(np.ceil(length[-1] / step_mm)), 4)
    at = (np.arange(count) + 0.5) / count * length[-1]
    points = np.column_stack([np.interp(at, length, mm[:, c]) for c in range(2)])
    way = np.roll(points, -1, axis=0) - np.roll(points, 1, axis=0)
    way /= np.maximum(np.linalg.norm(way, axis=1, keepdims=True), 1e-12)
    return points / pitch, np.column_stack([-way[:, 1], way[:, 0]])


def filled(mesh: TriangleMesh, plane: Plane, height: float = 0.0) -> np.ndarray:
    """Which pixel centres of the slice lie inside the mesh."""
    affine = plane.to_mm.copy()
    affine[:3, 3] += height * affine[:3, 2]
    return revoxelise(mesh, Volume(np.zeros((*plane.image.shape, 1), bool), affine))[:, :, 0]


def coverage(mesh: TriangleMesh, plane: Plane, layers: int = 7) -> np.ndarray:
    """Share of each pixel's thickness that the model fills: what a slice of that thickness sees."""
    share = plane.thickness_mm / plane.interval_mm
    heights = ((np.arange(layers) + 0.5) / layers - 0.5) * share
    return np.mean([filled(mesh, plane, h) for h in heights], axis=0)


@dataclass(frozen=True)
class Rim:
    """Points spread along the model's contours on one slice."""

    spots: np.ndarray
    """(row, column)"""
    outward: np.ndarray
    """Unit vectors out of the model, in mm along (row, column)."""
    each_mm: float


def rim(mesh: TriangleMesh, plane: Plane, step_mm: float | None = None) -> Rim:
    step = step_mm or float(plane.pitch.min()) / 2
    spots, normals = [], []
    for line in contours(mesh, plane):
        s, n = resampled(line, plane.pitch, step)
        spots.append(s)
        normals.append(n)
    if not spots:
        return Rim(np.zeros((0, 2)), np.zeros((0, 2)), step)
    s, n = np.concatenate(spots), np.concatenate(normals)
    # Which side is out follows from the handedness of the plane's axes alone.
    hand = np.sign(np.linalg.det(plane.to_mm[:3, :3]))
    return Rim(s, hand * n, step)


def outline_distance(mask: np.ndarray, pitch: np.ndarray) -> np.ndarray:
    """Signed distance in mm to the edge of a mask, positive outside, zero on the pixel border."""
    half = float(np.min(pitch)) / 2
    if not mask.any():
        return np.full(mask.shape, np.inf)
    inside = ndimage.distance_transform_edt(mask, sampling=pitch)
    outside = ndimage.distance_transform_edt(~mask, sampling=pitch)
    return np.where(mask, half - inside, outside - half)


def simulated(
    parts: list[tuple[TriangleMesh, float]], plane: Plane, background: float
) -> np.ndarray:
    """The slice as it would look if the body were the model alone: each part in one grey value.

    ``parts``: mesh and the value of its inside. A pixel that a part fills only in part, within the
    thickness of the slice, is mixed with the background.
    """
    out = np.full(plane.image.shape, float(background))
    free = np.ones(plane.image.shape)
    for mesh, value in parts:
        share = np.minimum(coverage(mesh, plane), free)
        out += share * (value - background)
        free -= share
    return out
