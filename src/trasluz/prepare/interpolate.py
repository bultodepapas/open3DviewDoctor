"""Shape-based interpolation of a label map between slices.

The rule
--------
On every measured slice, each label has a signed distance to its outline, in millimetres:
positive inside, negative outside (Raya and Udupa 1990). The distance is limited to the reach
either way: half a slice interval, or more for a structure where a longer reach predicts its own
measured slices better (``choose_reach``, see ``holdout``). A slice without the label counts as
"outside by the limit".
Between two slices the distances are interpolated along the slice axis with a cubic through the
four nearest slices (Catmull-Rom). A voxel takes the label with the largest positive distance,
or none; on an exact tie the lowest label number wins.

What follows from it
--------------------
- The measured slices come out unchanged.
- A label is only considered between two slices if at least one of them holds it, so a structure
  absent from both neighbours is never created there.
- A structure that ends between slices ends in a rounded cap, at most about half an interval past
  its last outline. Where it really ends is unknown: any point within the interval fits the scan.
- Beyond the first and last slice of the scan nothing is interpolated: the last outline is
  repeated for half an interval, which is where the voxels of the scan end.
- A part of a structure that moves sideways by more than about its own width between two slices is
  not connected; it shrinks towards each slice. Thin processes show this.
- Rounded caps take volume away, and more so from narrow structures: about 15 % from a 6 mm rod
  lying in 4.4 mm slices. Measure volumes on the label map before this stage, never after it.

The rule and the choice of the reach were settled on public data; see
experiments/thick-slice/README.md for the measurements.
"""

from __future__ import annotations

import math
from collections.abc import Collection, Mapping
from pathlib import Path

import numpy as np
from scipy import ndimage

from trasluz.core.hashing import sidecar_path, verify_sidecar, write_sidecar
from trasluz.core.volume import Volume, load_nifti, save_nifti

from .holdout import REACHES, USUAL_REACH, chosen_reach, compare_reaches
from .records import HoldOut, Interpolated, InterpolationRecord, StructureFill

METHODS = ("shape", "nearest")
#: Slices are filled in only if they are at least this many times as far apart as the pixels.
MIN_RATIO = 1.5


def slice_axis_of(volume: Volume) -> int:
    """The index axis with the largest spacing. Refuses when no axis stands out."""
    spacing = np.array(volume.spacing)
    axis = int(spacing.argmax())
    if np.delete(spacing, axis).max() > 0.99 * spacing[axis]:
        raise ValueError(f"no slice axis stands out in the spacing {spacing.round(4).tolist()} mm")
    return axis


def needs_filling(volume: Volume, limit_mm: float) -> bool:
    """Slices further apart than ``limit_mm`` and at least ``MIN_RATIO`` times as far as the pixels.

    The factor is a choice, not a measurement: on a coarse but even grid, adding slices along one
    axis would not address what limits the shape.
    """
    pixel, slices = sorted(volume.spacing)[1:]
    return slices > limit_mm and slices >= MIN_RATIO * pixel


def interpolate_labels(
    labels: Volume,
    *,
    target_spacing_mm: float,
    method: str = "shape",
    slice_axis: int | None = None,
    choose_reach: bool = True,
    reaches: Mapping[int, float] | None = None,
    usual_reach_for: Collection[int] = (),
) -> Interpolated:
    """Add slices until they are at most ``target_spacing_mm`` apart.

    Each slice becomes an odd number of thinner ones, the middle one being the slice itself, so
    the output fills exactly the same box as the input. The pixels within the slices, the order of
    the axes and the sign of the determinant do not change. Slices are filled in along the slice
    axis of the grid; on a sheared grid that is not the normal of the slices.

    ``choose_reach``: test on the measured slices, structure by structure, whether a longer reach
    than the usual one predicts them better, and use it where it does. A structure with too few
    outlines for the test keeps the usual reach, and so do all of them when this is off.
    ``reaches``: use these, by label and in slice intervals, instead of testing; for repeating a
    choice that was made before. Labels that are not named keep the usual reach.
    ``usual_reach_for``: labels that keep the usual reach although the test prefers another one,
    because a later check did not accept the surface the longer reach gave. The record says so.
    """
    data = labels.data
    if not np.issubdtype(data.dtype, np.integer):
        raise ValueError(f"a label map holds integers; got {data.dtype}")
    if data.size and data.min() < 0:
        raise ValueError("a label is negative")
    if method not in METHODS:
        raise ValueError(f"unknown method {method!r}; use one of {METHODS}")
    if not (math.isfinite(target_spacing_mm) and target_spacing_mm > 0):
        raise ValueError("target_spacing_mm must be a positive number")
    if slice_axis is None:
        if max(labels.spacing) <= target_spacing_mm * (1 + 1e-6):
            slice_axis = int(np.argmax(labels.spacing))  # nothing to add, so nothing to decide
        else:
            slice_axis = slice_axis_of(labels)
    elif slice_axis not in (0, 1, 2):
        raise ValueError("slice_axis is 0, 1 or 2")

    rows, cols = (a for a in range(3) if a != slice_axis)
    if abs(labels.direction[:, rows] @ labels.direction[:, cols]) > 1e-3:
        raise ValueError("the rows and columns of the slices are not at right angles")
    count = math.ceil(labels.spacing[slice_axis] / target_spacing_mm - 1e-6)
    n = count + 1 - count % 2
    slices = np.moveaxis(data, slice_axis, 2)
    out = np.repeat(slices, n, axis=2)
    interval = _interval_mm(labels, slice_axis)
    tests: dict[int, HoldOut] = {}
    reach: dict[int, float] = {}
    if method == "shape" and n > 1:
        pitch = (labels.spacing[rows], labels.spacing[cols])
        if reaches is not None and not all(r in REACHES for r in reaches.values()):
            raise ValueError(f"a reach is one of {REACHES}")
        if choose_reach and reaches is None:
            tests = _hold_out(slices, pitch, interval)
        reach = {int(v): (reaches or {}).get(int(v), USUAL_REACH) for v in np.unique(slices) if v}
        for v in usual_reach_for:
            if v in tests and chosen_reach(tests[v]) != USUAL_REACH:
                tests[v] = tests[v].model_copy(update={"result": "other_reach_not_accepted"})
        reach |= {v: chosen_reach(t) for v, t in tests.items()}
        limits = {v: r * interval for v, r in reach.items()}
        _fill(slices, out, n, pitch, limits, USUAL_REACH * interval)

    affine = labels.affine.copy()
    first = np.zeros(3)
    first[slice_axis] = -(n // 2) / n
    affine[:3, 3] = labels.index_to_patient(first)
    affine[:3, slice_axis] /= n
    volume = Volume(np.ascontiguousarray(np.moveaxis(out, 2, slice_axis)), affine)
    record = InterpolationRecord(
        method=method,
        slice_axis=slice_axis,
        slice_interval_mm=interval,
        output_interval_mm=interval / n,
        subdivisions=n,
        measured_output_slices=[k * n + n // 2 for k in range(slices.shape[2])],
        structures=[
            f.model_copy(
                update={"reach_intervals": reach.get(f.label), "hold_out": tests.get(f.label)}
            )
            for f in _fills(slices, out, n, interval / n, volume.voxel_volume_mm3)
        ],
    )
    return Interpolated(volume, record)


def _interval_mm(volume: Volume, axis: int) -> float:
    """Distance between neighbouring slices along their normal."""
    u, v = (volume.direction[:, a] for a in range(3) if a != axis)
    normal = np.cross(u, v)
    return float(abs(volume.affine[:3, axis] @ normal) / np.linalg.norm(normal))


# -- filling ----------------------------------------------------------------


def _hold_out(slices: np.ndarray, pitch, interval: float) -> dict[int, HoldOut]:
    fields = _Fields(slices, pitch, max(REACHES) * 2 * interval)
    tests = {}
    for v, box in fields.boxes.items():

        def outline(k: int, v=v, box=box) -> np.ndarray:
            fields.forget_before(k - 3)
            return slices[:, :, k][box] == v

        tests[v] = compare_reaches(
            fields.present[v], outline, lambda k, v=v: fields.at(v, k), pitch, interval
        )
        fields.forget_before(slices.shape[2])
    return tests


def _fill(slices, out, n: int, pitch, limits: dict[int, float], usual: float) -> None:
    """Overwrite the slices of ``out`` between measured ones. Holds one interval at a time.

    ``limits`` in mm, one per label and none below ``usual``.

    Two structures in contact share an outline. With one reach they give way to each other at the
    same place. With two reaches a thin gap can open between them. So where one structure follows
    on another with a different reach and neither claims a voxel, the usual reach decides it.
    """
    if not limits:
        return
    fields = _Fields(slices, pitch, limits)
    limit_of = np.zeros(int(slices.max()) + 1)
    limit_of[list(limits)] = list(limits.values())
    shares = [_catmull_rom(m / n) for m in range(1, n)]
    for k in range(slices.shape[2] - 1):
        here = [v for v in fields.boxes if fields.present[v][k : k + 2].any()]
        a, b = slices[:, :, k], slices[:, :, k + 1]
        seam = (a != 0) & (b != 0) & (limit_of[a] != limit_of[b])
        claims = _Claims((n - 1, *a.shape), slices.dtype)
        by_usual = _Claims((n - 1, *a.shape), slices.dtype) if seam.any() else None
        for v in here:
            box = fields.boxes[v]
            around = [fields.at(v, q) for q in (k - 1, k, k + 1, k + 2)]
            for m, share in enumerate(shares):
                claims.add(m, box, v, sum(w * f for w, f in zip(share, around, strict=True)))
            if by_usual is not None:
                around = [np.clip(f, -usual, usual) for f in around]
                for m, share in enumerate(shares):
                    by_usual.add(m, box, v, sum(w * f for w, f in zip(share, around, strict=True)))
        won = claims.won
        if by_usual is not None:
            won = np.where((won == 0) & seam, by_usual.won, won)
        start = k * n + n // 2 + 1
        out[:, :, start : start + n - 1] = np.moveaxis(won, 0, 2)
        fields.forget_before(k)


class _Claims:
    """Which label has the largest positive value at each voxel between two slices."""

    def __init__(self, shape: tuple[int, ...], dtype) -> None:
        self.best = np.zeros(shape, dtype=np.float32)
        self.won = np.zeros(shape, dtype=dtype)

    def add(self, layer: int, box, label: int, value: np.ndarray) -> None:
        best = self.best[layer][box]
        better = value > best
        best[better] = value[better]
        self.won[layer][box][better] = label


class _Fields:
    """Limited signed distances per label and slice, computed once and dropped when passed.

    ``limits``: in millimetres, one for all labels or one each.
    """

    def __init__(self, slices: np.ndarray, pitch, limits: float | dict[int, float]) -> None:
        self.slices, self.pitch = slices, pitch
        labels = [int(x) for x in np.unique(slices) if x]
        self.limits = limits if isinstance(limits, dict) else dict.fromkeys(labels, limits)
        self.boxes: dict[int, tuple[slice, slice]] = {}
        self.present: dict[int, np.ndarray] = {}
        self._kept: dict[tuple[int, int], np.ndarray] = {}
        for v in labels:
            # Outside this margin every distance is at the limit, so cropping changes nothing.
            margin = [math.ceil(self.limits[v] / p) + 2 for p in pitch]
            inside = slices == v
            box = []
            for axis, extra in enumerate(margin):
                hit = np.flatnonzero(inside.any(axis=(1 - axis, 2)))
                box.append(slice(max(hit[0] - extra, 0), hit[-1] + extra + 1))
            self.boxes[v] = (box[0], box[1])
            self.present[v] = inside.any(axis=(0, 1))

    def at(self, label: int, k: int) -> np.ndarray:
        k = min(max(k, 0), self.slices.shape[2] - 1)
        if (label, k) not in self._kept:
            mask = self.slices[:, :, k][self.boxes[label]] == label
            self._kept[label, k] = _signed_distance(mask, self.pitch, self.limits[label])
        return self._kept[label, k]

    def forget_before(self, k: int) -> None:
        self._kept = {key: f for key, f in self._kept.items() if key[1] >= k}


def _signed_distance(mask: np.ndarray, pitch, limit: float) -> np.ndarray:
    """Millimetres to the outline, positive inside, limited to +-``limit``.

    The edge of the image is not an outline. The outline runs between pixel centres, hence the
    half pixel; it only has to be the same on both sides.
    """
    if not mask.any() or mask.all():
        return np.full(mask.shape, limit if mask.any() else -limit, dtype=np.float32)
    half = min(pitch) / 2
    inside = ndimage.distance_transform_edt(mask, sampling=pitch) - half
    outside = half - ndimage.distance_transform_edt(~mask, sampling=pitch)
    return np.clip(np.where(mask, inside, outside), -limit, limit).astype(np.float32)


def _catmull_rom(t: float) -> tuple[float, float, float, float]:
    """Weights of the four slices around a point at fraction ``t`` between the middle two."""
    return (
        0.5 * (-t + 2 * t**2 - t**3),
        0.5 * (2 - 5 * t**2 + 3 * t**3),
        0.5 * (t + 4 * t**2 - 3 * t**3),
        0.5 * (-(t**2) + t**3),
    )


# -- the record -------------------------------------------------------------


def _fills(slices, out, n: int, step: float, voxel_mm3: float) -> list[StructureFill]:
    top = int(slices.max(initial=0)) + 1
    before = np.stack([np.bincount(s.ravel(), minlength=top) for s in np.moveaxis(slices, 2, 0)])
    after = np.stack([np.bincount(s.ravel(), minlength=top) for s in np.moveaxis(out, 2, 0)])
    rows = []
    for v in np.flatnonzero(before.sum(axis=0)):
        if v == 0:
            continue
        measured, filled = np.flatnonzero(before[:, v]), np.flatnonzero(after[:, v])
        outer = measured[[0, -1]] * n + n // 2
        volume, repeated = after[:, v].sum(), before[:, v].sum() * n
        rows.append(
            StructureFill(
                label=int(v),
                measured_slices=len(measured),
                extent_mm=float((filled[-1] - filled[0] + 1) * step),
                filled_mm=float((len(filled) - len(measured)) * step),
                beyond_outer_outlines_mm=(
                    float((outer[0] - filled[0]) * step),
                    float((filled[-1] - outer[1]) * step),
                ),
                cut_by_scan=bool(measured[0] == 0 or measured[-1] == len(before) - 1),
                volume_mm3=float(volume * voxel_mm3),
                volume_change_pct=float(100 * (volume - repeated) / repeated),
            )
        )
    return rows


# -- files ------------------------------------------------------------------


def interpolate_files(
    labels_path: str | Path,
    out_dir: str | Path,
    *,
    target_spacing_mm: float,
    method: str = "shape",
    choose_reach: bool = True,
    usual_reach_for: Collection[int] = (),
) -> InterpolationRecord:
    """The stage as a file-to-file step: ``labels.nii.gz`` and ``interpolation.json``."""
    if sidecar_path(labels_path).exists():
        verify_sidecar(labels_path)
    done = interpolate_labels(
        load_nifti(labels_path),
        target_spacing_mm=target_spacing_mm,
        method=method,
        choose_reach=choose_reach,
        usual_reach_for=usual_reach_for,
    )
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    save_nifti(done.volume, out / "labels.nii.gz")
    write_sidecar(out / "labels.nii.gz")
    done.record.save(out / "interpolation.json")
    write_sidecar(out / "interpolation.json")
    return done.record
