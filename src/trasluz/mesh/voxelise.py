"""Putting a mesh back on a voxel grid, and the check that small structures survive it."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from trasluz.core.volume import Volume

from .surface import TriangleMesh
from .threads import in_threads


def revoxelise(mesh: TriangleMesh, grid: Volume, chunk: int = 2_000_000) -> np.ndarray:
    """Boolean array on ``grid``: True where the voxel centre lies inside the mesh.

    Counts signed crossings along k. Sample lines are moved by about a millionth
    of a voxel, so that none meets an edge of a grid-aligned mesh.
    """
    p = grid.patient_to_index(mesh.points) - np.array([1.234e-6, 2.718e-6, 0.0])
    ni, nj, nk = grid.shape
    crossings = np.zeros((ni, nj, nk + 1), dtype=np.int32)
    corner = p[mesh.triangles][:, :, :2]
    lo = np.maximum(np.ceil(corner.min(axis=1)), 0).astype(np.int64)
    hi = np.minimum(np.floor(corner.max(axis=1)), [ni - 1, nj - 1]).astype(np.int64)
    size = np.maximum(hi - lo + 1, 0)
    count = size[:, 0] * size[:, 1]
    hit = np.flatnonzero(count)
    batches = np.cumsum(count[hit]) // chunk
    for b in np.unique(batches):
        sel = hit[batches == b]
        tri = np.repeat(sel, count[sel])
        n = np.arange(len(tri)) - np.repeat(np.cumsum(count[sel]) - count[sel], count[sel])
        i = lo[tri, 0] + n // size[tri, 1]
        j = lo[tri, 1] + n % size[tri, 1]
        _add_crossings(crossings, p, mesh.triangles[tri], i, j, nk)
    return np.cumsum(crossings, axis=2)[:, :, :nk] != 0


def _add_crossings(crossings, p, triangles, i, j, nk) -> None:
    """Add +1 or -1 at the first voxel past each place where a k-line meets a triangle."""
    at = np.stack([i, j], axis=1).astype(np.float64)
    weights = []
    for n in range(3):
        a, b = triangles[:, (n + 1) % 3], triangles[:, (n + 2) % 3]
        # Same operand order from both sides of an edge, so rounding cannot open a gap.
        swap = a > b
        first, second = np.where(swap, b, a), np.where(swap, a, b)
        d, e = p[second, :2] - p[first, :2], at - p[first, :2]
        cross = d[:, 0] * e[:, 1] - d[:, 1] * e[:, 0]
        cross = np.where(cross == 0.0, np.finfo(float).tiny, cross)
        weights.append(np.where(swap, -cross, cross))
    w = np.stack(weights, axis=1)
    up, down = np.all(w > 0, axis=1), np.all(w < 0, axis=1)
    keep = up | down
    w = w[keep]
    z = np.einsum("ij,ij->i", w, p[triangles[keep], 2]) / w.sum(axis=1)
    k = np.clip(np.ceil(z), 0, nk).astype(np.int64)
    np.add.at(crossings, (i[keep], j[keep], k), np.where(up[keep], -1, 1))


def surface_fraction(mask: np.ndarray) -> float:
    """Share of the mask's voxels that have at least one face on the outside."""
    m = np.pad(mask, 1)
    core = m.copy()
    for axis in range(3):
        core &= np.roll(m, 1, axis) & np.roll(m, -1, axis)
    return 1.0 - core.sum() / m.sum()


#: Larger structures average out where single voxel centres fall.
_SMALL = 50_000
#: The limits of gate 5 (trasluz.verify.roundtrip.RoundTripLimits), and what counts as thin.
_CHANGE, _CHANGE_THIN, _THIN = 0.02, 0.05, 0.5


def volume_limit(mask: np.ndarray) -> float:
    """Largest relative change of volume that gate 5 accepts for this mask."""
    return _CHANGE_THIN if surface_fraction(mask) >= _THIN else _CHANGE


@dataclass(frozen=True)
class SmallStructures:
    """The masks of small structures by number, to count the voxels a mesh of them holds.

    A few hundred voxels can change by several percent although the enclosed volume
    is right. Gate 5 refuses such a mesh; the mesh stage therefore checks it first.
    """

    masks: dict[int, Volume]
    limits: dict[int, float]

    @classmethod
    def of(cls, labels: Volume, boxes: list) -> SmallStructures:
        """``boxes`` as scipy.ndimage.find_objects gives them, for labels 1..n."""
        masks, limits = {}, {}
        for number, box in enumerate(boxes, start=1):
            # Room for a surface that moved outwards.
            room = tuple(
                slice(max(b.start - 4, 0), min(b.stop + 4, n))
                for b, n in zip(box, labels.shape, strict=True)
            )
            if np.prod([b.stop - b.start for b in box]) > 200 * _SMALL:
                continue
            mask = labels.data[room] == number
            if mask.sum() > _SMALL:
                continue
            affine = labels.affine.copy()
            affine[:3, 3] = labels.index_to_patient(np.array([r.start for r in room]))
            masks[number] = Volume(data=mask, affine=affine)
            limits[number] = volume_limit(mask)
        return cls(masks, limits)

    def changed(self, meshes: dict[int, TriangleMesh]) -> list[int]:
        """Numbers of the small structures whose mesh holds too many or too few voxels."""

        def off(number: int) -> bool:
            count = self.masks[number].data.sum()
            found = revoxelise(meshes[number], self.masks[number]).sum()
            return abs(found / count - 1) > self.limits[number]

        numbers = [n for n in self.masks if n in meshes]
        return [n for n, bad in zip(numbers, in_threads(off, numbers), strict=True) if bad]
