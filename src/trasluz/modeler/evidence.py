"""What the scan says about one structure, and how far any point is from it.

The only evidence is the label map on the scan's own grid. On a slice, the outline is known to
about one pixel. Between two slices the outline is not known, but it is bounded: a surface point
is supported when it lies between the two outlines, that is, not outside both and not deep inside
both. ``distance_to_evidence`` measures how far a point is from that zone, in millimetres.

    outside both outlines  -> something was added that no slice shows
    deep inside both       -> something was removed that both slices show

The rule needs no model of the anatomy and does not prefer one way of filling the gap over
another. On a scan with thin slices the zone is about a voxel wide and the rule is simply "stay at
the voxel boundary".
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property

import numpy as np
from scipy import ndimage

from trasluz.core.volume import Volume
from trasluz.mesh import TriangleMesh
from trasluz.mesh.voxelise import revoxelise

#: Stands for "no outline on this slice", in mm.
_ABSENT = 1e4
_PAD = 6


def slices_last(volume: Volume, axis: int) -> Volume:
    """The same volume with the slice axis as its third axis. No voxel moves in the patient."""
    order = [a for a in range(3) if a != axis] + [axis]
    return Volume(volume.data.transpose(order), volume.affine[:, [*order, 3]])


def signed_outline(mask: np.ndarray, pitch: tuple[float, float]) -> np.ndarray:
    """Distance to the outline of each slice in mm, positive inside; as in ``trasluz.prepare``."""
    out = np.empty(mask.shape, dtype=np.float32)
    half = min(pitch) / 2
    for k in range(mask.shape[2]):
        m = mask[:, :, k]
        if not m.any():
            out[:, :, k] = -_ABSENT
        elif m.all():
            out[:, :, k] = _ABSENT
        else:
            inside = ndimage.distance_transform_edt(m, sampling=pitch)
            outside = ndimage.distance_transform_edt(~m, sampling=pitch)
            out[:, :, k] = np.where(m, inside - half, half - outside)
    return out


@dataclass(frozen=True)
class Evidence:
    """One structure's voxels on the scan's grid, slice axis last, with a border of empty voxels."""

    mask: Volume
    others: np.ndarray
    """Labels of other structures on the same crop (0: none)."""
    pixel_mm: float
    """Within a slice: the coarser of the scan's pixel and the grid the labels were made on."""
    interval_mm: float
    scan_ends: tuple[int, int]
    """Crop index of the first and the last slice of the scan."""

    @classmethod
    def of(
        cls,
        labels: Volume,
        label: int,
        slice_axis: int,
        model_resolution_mm: float | None = None,
        box: tuple[slice, ...] | None = None,
    ) -> Evidence:
        view = slices_last(labels, slice_axis)
        if box is None:
            where = np.argwhere(view.data == label)
            if not len(where):
                raise ValueError(f"label {label} has no voxel, so there is no evidence")
            lo, hi = where.min(axis=0), where.max(axis=0) + 1
        else:
            order = [a for a in range(3) if a != slice_axis] + [slice_axis]
            lo = np.array([box[a].start for a in order])
            hi = np.array([box[a].stop for a in order])
        start, stop = lo - _PAD, hi + _PAD
        inner = tuple(
            slice(max(a, 0), min(b, n)) for a, b, n in zip(start, stop, view.shape, strict=True)
        )
        border = [
            (s.start - a, b - s.stop) for s, a, b in zip(inner, start, stop, strict=True)
        ]
        part = np.pad(view.data[inner], border)
        affine = view.affine.copy()
        affine[:3, 3] = view.index_to_patient(start)
        mask = part == label
        coarse = model_resolution_mm or 0.0
        return cls(
            Volume(mask, affine),
            np.where(mask, 0, part),
            float(max(*view.spacing[:2], coarse)),
            float(max(view.spacing[2], coarse)),
            (int(-start[2]), int(view.shape[2] - 1 - start[2])),
        )

    # -- derived maps ---------------------------------------------------------

    @cached_property
    def outline(self) -> np.ndarray:
        """Signed distance to the outline on each slice, in mm."""
        return signed_outline(self.mask.data, self.mask.spacing[:2])

    @cached_property
    def _away(self) -> np.ndarray:
        """Distance in mm to the nearest voxel of the structure, on any slice."""
        return ndimage.distance_transform_edt(
            ~self.mask.data, sampling=self.mask.spacing
        ).astype(np.float32)

    @cached_property
    def pieces(self) -> tuple[np.ndarray, int]:
        """Connected pieces of the label map (faces, edges and corners connect)."""
        return ndimage.label(self.mask.data, np.ones((3, 3, 3)))

    @cached_property
    def slices(self) -> np.ndarray:
        """Crop indices of the slices that show the structure."""
        return np.flatnonzero(self.mask.data.any(axis=(0, 1)))

    @cached_property
    def volume_mm3(self) -> float:
        return float(self.mask.data.sum() * self.mask.voxel_volume_mm3)

    def centre_mm(self) -> np.ndarray:
        return self.mask.index_to_patient(np.argwhere(self.mask.data)).mean(axis=0)

    # -- the measure ----------------------------------------------------------

    def _sample(self, field: np.ndarray, index: np.ndarray) -> np.ndarray:
        return ndimage.map_coordinates(field, index.T, order=1, mode="nearest")

    def on_slice(self, index: np.ndarray, k: np.ndarray) -> np.ndarray:
        """Signed distance to the outline of slice ``k`` at in-plane positions. Positive inside."""
        at = np.column_stack([index[:, :2], np.clip(k, 0, self.mask.shape[2] - 1)])
        # A slice without the structure has no outline; then the nearest voxel on any slice counts.
        return np.maximum(self._on(index, k), -self._sample(self._away, at))

    def _on(self, index: np.ndarray, k: np.ndarray) -> np.ndarray:
        at = np.column_stack([index[:, :2], np.clip(k, 0, self.mask.shape[2] - 1)])
        limit = np.array(self.mask.shape[:2]) - 1.0
        off = np.clip(index[:, :2], 0, limit) - index[:, :2]
        extra = np.linalg.norm(off * self.mask.spacing[:2], axis=1)
        return self._sample(self.outline, at) - extra

    def distance_to_evidence(self, points: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Per point, in mm: (outside what any slice shows, inside what both slices show).

        At least one of the two is zero. A position along the slice axis is trusted to one pixel,
        the same as a position within the slice.
        """
        index = self.mask.patient_to_index(points)
        slack = min(0.5, self.pixel_mm / self.mask.spacing[2])
        best_out = np.full(len(points), np.inf)
        best_in = np.full(len(points), np.inf)
        for shift in (0.0, -slack, slack):
            z = index[:, 2] + shift
            exact = np.abs(z - np.rint(z)) < 1e-6
            low = np.where(exact, np.rint(z), np.floor(z))
            a = self._on(index, low)
            b = np.where(exact, a, self._on(index, low + 1))
            out = np.maximum(-np.maximum(a, b), 0.0)
            deep = np.maximum(np.minimum(a, b), 0.0)
            better = np.maximum(out, deep) < np.maximum(best_out, best_in)
            best_out = np.where(better, out, best_out)
            best_in = np.where(better, deep, best_in)
        limit = np.array(self.mask.shape) - 1.0
        clamped = np.clip(index, 0, limit)
        extra = np.linalg.norm((clamped - index) * self.mask.spacing, axis=1)
        away = self._sample(self._away, clamped) + extra
        best_out = np.minimum(best_out, away)
        return np.maximum(best_out, self.beyond_scan(points)), best_in

    def beyond_scan(self, points: np.ndarray) -> np.ndarray:
        """How far each point lies past the first or last slice's outer face, in mm."""
        z = self.mask.patient_to_index(points)[:, 2]
        first, last = self.scan_ends
        over = np.maximum(np.maximum(first - 0.5 - z, z - last - 0.5), 0.0) * self.mask.spacing[2]
        return np.where(over > 1e-3, over, 0.0)

    # -- the candidate on the scan's own slices -------------------------------

    def filled_voxels(self, mesh: TriangleMesh) -> np.ndarray:
        """Which voxel centres of the crop the mesh holds."""
        return revoxelise(mesh, self.mask)

    def sections(
        self, mesh: TriangleMesh
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """Where the mesh cuts the scan's slices: (slice, length, signed distance, place), in mm.

        One entry per piece of outline, measured at its middle. Positive: the mesh's outline runs
        inside the label's, so the mesh is smaller there.
        """
        index = self.mask.patient_to_index(mesh.points)
        # A point exactly on a slice would make the cut ambiguous.
        z = index[:, 2] + 1.7e-6
        t = mesh.triangles
        low = np.ceil(z[t].min(axis=1)).astype(int)
        count = np.maximum(np.ceil(z[t].max(axis=1)).astype(int) - low, 0)
        tri = np.repeat(np.arange(len(t)), count)
        step = np.arange(len(tri)) - np.repeat(np.cumsum(count) - count, count)
        k = low[tri] + step
        ends, found = np.zeros((len(tri), 2, 2)), np.zeros(len(tri), dtype=int)
        for a, b in ((0, 1), (1, 2), (2, 0)):
            p, q = t[tri, a], t[tri, b]
            cut = (z[p] < k) != (z[q] < k)
            w = (k[cut] - z[p[cut]]) / (z[q[cut]] - z[p[cut]])
            spot = index[p[cut], :2] + w[:, None] * (index[q[cut], :2] - index[p[cut], :2])
            row = np.flatnonzero(cut)
            ends[row, np.minimum(found[row], 1)] = spot
            found[row] += 1
        length = np.linalg.norm((ends[:, 1] - ends[:, 0]) * self.mask.spacing[:2], axis=1)
        middle = ends.mean(axis=1)
        place = self.mask.index_to_patient(np.column_stack([middle, k]))
        return k, length, self.on_slice(middle, k), place
