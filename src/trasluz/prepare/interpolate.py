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
from collections.abc import Collection, Mapping, Sequence
from pathlib import Path

import numpy as np
from scipy import ndimage

from trasluz.core.hashing import sidecar_path, verify_sidecar, write_sidecar
from trasluz.core.volume import Volume, load_nifti, save_nifti

from .holdout import REACHES, USUAL_REACH, chosen_reach, compare_reaches, other_series_help
from .records import HoldOut, Interpolated, InterpolationRecord, SideView, StructureFill

METHODS = ("shape", "nearest")
#: Beside a label map: how far each voxel is from the outline next to it, in mm.
OUTLINE_NAME = "outline.nii.gz"
#: Shares of four slices halfway between the middle two, as the hold-out test uses them.
_HALF_SHARE = (-1 / 16, 9 / 16, 9 / 16, -1 / 16)
#: Between two slices another series may put the outline this many pixels past the outlines of
#: both. Gate 5 allows two between surface and voxels, and smoothing needs a part of that. With
#: 1.0 it refused a third of the vertebrae in three development cases, with 0.5 one in fifteen;
#: the error against the truth was the same (experiments/thick-slice/README.md). Those counts are
#: from before the distance at a shared border was corrected (``to_the_border``).
BEYOND_PIXELS = 0.5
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
    outline: Volume | None = None,
    subvoxel: bool = False,
    others: Sequence[SideView] = (),
    model_view: SideView | None = None,
    model_view_for: Collection[int] = (),
    model_view_as_is_for: Collection[int] = (),
    model_view_holds: Mapping[int, int] | None = None,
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
    ``usual_reach_for``: labels that keep the usual reach and take nothing from other series
    although the test prefers it, because a later check did not accept the surface that gave. The
    record says so.
    ``outline``: how far each voxel is from the outline next to it, in mm (``refine``), on the
    grid of ``labels``. Without it the outline runs halfway between two pixels.
    ``subvoxel``: also give that distance for the result, so that a surface can be drawn between
    the voxel centres. Always given when ``outline`` is.
    ``others``: the same structures as other series of the study show them (``trasluz.fuse``), on
    the grid of the result (``filled_grid``). They say how the shape departs, between two slices,
    from what the slices alone predict; on the slices themselves they change nothing. Used for a
    structure only when hidden slices are predicted better with them than without.
    ``model_view``: what the segmentation model itself drew between the slices, on the same grid.
    Used in the same way, for the labels in ``model_view_for`` that no other series helps. There is
    no test for it here: the model saw every slice, so none can be hidden from it. It is the
    model's reading, and the record says so.
    ``model_view_as_is_for``: those of ``model_view_for`` for which what the model drew is taken as
    it is between the slices, and not only how it departs from what the slices predict.
    ``model_view_holds``: a label of these and the one that lies inside it, as the cord lies in the
    canal. In ``model_view`` the outer one is then drawn whole. It gets all of that but what the inner
    one holds here, which is filled in by its own rule: no gap opens between them and neither gives way.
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
    if outline is not None and not outline.same_grid(labels):
        raise ValueError("the distances to the outline are not on the grid of the labels")
    slices = np.moveaxis(data, slice_axis, 2)
    near = None if outline is None else np.moveaxis(outline.data, slice_axis, 2)
    out = np.repeat(slices, n, axis=2)
    away = np.zeros(out.shape, np.float16) if subvoxel or outline is not None else None
    interval = _interval_mm(labels, slice_axis)
    tests: dict[int, HoldOut] = {}
    reach: dict[int, float] = {}
    helped: set[int] = set()
    by_model: set[int] = set()
    as_is: set[int] = set()
    grid = filled_grid(labels, target_spacing_mm, slice_axis) if others or model_view else None
    if not all(o.labels.same_grid(grid) for o in [*others, *([model_view] if model_view else [])]):
        raise ValueError("another series is not on the grid of the result")

    def turned(view: SideView) -> tuple[np.ndarray, ...]:
        return tuple(np.moveaxis(v.data, slice_axis, 2) for v in (view.labels, view.outline, view.weight))

    views = [turned(o) for o in others]
    if method == "shape" and n > 1:
        pitch = (labels.spacing[rows], labels.spacing[cols])
        if reaches is not None and not all(r in REACHES for r in reaches.values()):
            raise ValueError(f"a reach is one of {REACHES}")
        if choose_reach and reaches is None:
            tests = _hold_out(slices, pitch, interval, near, views, n)
            helped = {v for v, t in tests.items() if other_series_help(t)} - set(usual_reach_for)
        reach = {int(v): (reaches or {}).get(int(v), USUAL_REACH) for v in np.unique(slices) if v}
        for v in usual_reach_for:
            if v in tests and chosen_reach(tests[v]) != USUAL_REACH:
                tests[v] = tests[v].model_copy(update={"result": "other_reach_not_accepted"})
        reach |= {v: chosen_reach(t) for v, t in tests.items()}
        limits = {v: r * interval for v, r in reach.items()}
        if model_view is not None:
            by_model = (set(model_view_for) & set(reach)) - helped - set(usual_reach_for)
        used = [(views, helped), ([turned(model_view)] if by_model else [], by_model)]
        as_is = by_model & set(model_view_as_is_for)
        holds = {a: b for a, b in (model_view_holds or {}).items() if a in as_is and b in reach}
        _fill(slices, out, n, pitch, limits, USUAL_REACH * interval, near, away, used, as_is, holds)
    elif away is not None:
        away[...] = 0.5 if near is None else np.repeat(near, n, axis=2)

    affine = labels.affine.copy()
    first = np.zeros(3)
    first[slice_axis] = -(n // 2) / n
    affine[:3, 3] = labels.index_to_patient(first)
    affine[:3, slice_axis] /= n
    volume = Volume(np.ascontiguousarray(np.moveaxis(out, 2, slice_axis)), affine)
    if away is not None:
        away = volume.with_data(np.ascontiguousarray(np.moveaxis(away, 2, slice_axis)))
    record = InterpolationRecord(
        method=method,
        slice_axis=slice_axis,
        slice_interval_mm=interval,
        output_interval_mm=interval / n,
        subdivisions=n,
        measured_output_slices=[k * n + n // 2 for k in range(slices.shape[2])],
        structures=[
            f.model_copy(
                update={
                    "reach_intervals": reach.get(f.label),
                    "hold_out": tests.get(f.label),
                    "other_series": f.label in helped,
                    "model_between": f.label in by_model,
                    "model_as_is": f.label in as_is,
                }
            )
            for f in _fills(slices, out, n, interval / n, volume.voxel_volume_mm3)
        ],
    )
    return Interpolated(volume, record, away)


def filled_grid(labels: Volume, target_spacing_mm: float, slice_axis: int | None = None) -> Volume:
    """The grid ``interpolate_labels`` gives back, with nothing on it."""
    axis = slice_axis_of(labels) if slice_axis is None else slice_axis
    count = math.ceil(labels.spacing[axis] / target_spacing_mm - 1e-6)
    n = count + 1 - count % 2
    affine, first, shape = labels.affine.copy(), np.zeros(3), list(labels.shape)
    first[axis] = -(n // 2) / n
    affine[:3, 3] = labels.index_to_patient(first)
    affine[:3, axis] /= n
    shape[axis] *= n
    return Volume(np.broadcast_to(np.uint8(0), shape), affine)


def _interval_mm(volume: Volume, axis: int) -> float:
    """Distance between neighbouring slices along their normal."""
    u, v = (volume.direction[:, a] for a in range(3) if a != axis)
    normal = np.cross(u, v)
    return float(abs(volume.affine[:3, axis] @ normal) / np.linalg.norm(normal))


# -- filling ----------------------------------------------------------------


def _hold_out(
    slices: np.ndarray, pitch, interval: float, near=None, views=(), n: int = 1
) -> dict[int, HoldOut]:
    fields = _Fields(slices, pitch, max(REACHES) * 2 * interval, near)
    others = _Others(views, n, fields)
    tests = {}
    for v, box in fields.boxes.items():

        def outline(k: int, v=v, box=box) -> np.ndarray:
            fields.forget_before(k - 3)
            return slices[:, :, k][box] == v

        def aside(k: int, far, limit: float, v=v) -> np.ndarray:
            return others.adds(v, k * n + n // 2, far, _HALF_SHARE, limit)

        tests[v] = compare_reaches(
            fields.present[v],
            outline,
            lambda k, v=v: fields.at(v, k),
            pitch,
            interval,
            aside if views else None,
        )
        fields.forget_before(slices.shape[2])
        others.forget_before(slices.shape[2] * n)
    return tests


def _fill(
    slices,
    out,
    n: int,
    pitch,
    limits: dict[int, float],
    usual: float,
    near=None,
    away=None,
    used=(),
    as_is=frozenset(),
    holds=None,
) -> None:
    """Overwrite the slices of ``out`` between measured ones. Holds one interval at a time.

    ``limits`` in mm, one per label and none below ``usual``. ``away``, when given, receives how
    far each voxel is from the outline next to it. ``used``: pairs of views and the labels they
    shape between the slices. ``as_is``: the labels whose shape in the view is taken as it is;
    ``holds``: which label lies inside one of them.

    Two structures in contact share an outline. With one reach they give way to each other at the
    same place. With two reaches a thin gap can open between them. So where one structure follows
    on another with a different reach and neither claims a voxel, the usual reach decides it.
    """
    if not limits:
        return
    fields = _Fields(slices, pitch, limits, near)
    others = {v: aside for views, labels in used for aside in [_Others(views, n, fields)] for v in labels}
    holds = holds or {}

    def boxed(v: int, q: int, box) -> np.ndarray:
        """The distances of one label in the box of another."""
        whole = np.full(slices.shape[:2], -limits[v], np.float32)
        whole[fields.boxes[v]] = fields.at(v, q)
        return whole[box]

    limit_of = np.zeros(int(slices.max()) + 1)
    limit_of[list(limits)] = list(limits.values())
    shares = [_catmull_rom(m / n) for m in range(1, n)]
    for k in range(slices.shape[2] - 1):
        here = [v for v in fields.boxes if fields.present[v][k : k + 2].any()]
        a, b = slices[:, :, k], slices[:, :, k + 1]
        seam = (a != 0) & (b != 0) & (limit_of[a] != limit_of[b])
        claims = _Claims((n - 1, *a.shape), slices.dtype, usual if away is not None else None)
        by_usual = _Claims((n - 1, *a.shape), slices.dtype) if seam.any() else None

        for v in here:
            box = fields.boxes[v]
            around = [fields.at(v, q) for q in (k - 1, k, k + 1, k + 2)]
            far = tuple(min(max(q, 0), slices.shape[2] - 1) for q in (k - 1, k, k + 1, k + 2))

            def claim(to: _Claims, around, limit: float, v=v, box=box, far=far, k=k) -> None:
                held = [boxed(holds[v], q, box) for q in (k - 1, k, k + 1, k + 2)] if v in holds else None
                if held is not None:  # the two as one; the inner one is taken out again below
                    around = [np.maximum(f, h) for f, h in zip(around, held, strict=True)]
                for m, share in enumerate(shares):
                    value = sum(w * f for w, f in zip(share, around, strict=True))
                    if v in others:
                        layer = k * n + n // 2 + 1 + m
                        if v in as_is:
                            there, known = others[v].itself(v, layer, limit)
                            there = np.where(known > 0, there, value)
                        else:
                            there = value + others[v].adds(v, layer, far, share, limit)
                        room = BEYOND_PIXELS * min(pitch)
                        low = np.minimum(value, np.minimum(around[1], around[2]) - room)
                        high = np.maximum(value, np.maximum(around[1], around[2]) + room)
                        value = np.clip(there, low, high)
                    if held is not None:
                        value = np.minimum(value, -sum(w * h for w, h in zip(share, held, strict=True)))
                    to.add(m, box, v, value)

            claim(claims, around, limits[v])
            if by_usual is not None:
                claim(by_usual, [np.clip(f, -usual, usual) for f in around], usual)
        won = claims.won
        if by_usual is not None:
            won = np.where((won == 0) & seam, by_usual.won, won)
        start = k * n + n // 2 + 1
        out[:, :, start : start + n - 1] = np.moveaxis(won, 0, 2)
        if away is not None:
            away[:, :, start : start + n - 1] = np.moveaxis(claims.distance(), 0, 2)
        fields.forget_before(k)
        for aside in others.values():
            aside.forget_before((k - 1) * n)
    if away is None:
        return
    for k in range(slices.shape[2]):
        here = _Claims((1, *slices.shape[:2]), slices.dtype, usual)
        for v in fields.boxes:
            if fields.present[v][k]:
                here.add(0, fields.boxes[v], v, fields.at(v, k))
        fields.forget_before(k)
        # Past the first and last slice the outline is repeated.
        first = 0 if k == 0 else k * n + n // 2
        last = out.shape[2] if k == slices.shape[2] - 1 else k * n + n // 2 + 1
        away[:, :, first:last] = here.distance()[0][:, :, None]


def to_the_border(best: np.ndarray, second: np.ndarray) -> np.ndarray:
    """How far each voxel is from where its structure ends, in mm, never negative.

    ``best`` and ``second``: the two largest signed distances there, each to one structure's own
    outline. Structures in contact may both claim a strip. It is divided where the two distances
    are equal, and that is where the structure ends, not at its own outline farther on.
    """
    shared = np.maximum((best - second) / 2, 1e-3)  # 0 would mean "not known"
    return np.where(best > 0, np.minimum(best, shared), np.abs(best))


class _Others:
    """What other series add to the shape between two slices of the first one.

    Another series is seldom exactly in register, and its model draws a little differently. So its
    outline is not used, only how it departs, at a place between two slices, from what the same
    interpolation makes of its own outlines on those slices. A constant offset cancels.
    """

    def __init__(self, views, n: int, fields: _Fields) -> None:
        self.n, self.views = n, []
        for labels, near, weight in views:
            own = _Fields.__new__(_Fields)
            own.slices, own.pitch, own.near = labels, fields.pitch, near
            own.limits, own.boxes, own.present, own._kept = fields.limits, fields.boxes, {}, {}
            self.views.append((own, weight))

    def adds(self, label: int, layer: int, far, share, limit: float) -> np.ndarray:
        """At one output slice. ``far``: the slices of the scan it is interpolated from."""
        total, known = 0.0, 0.0
        for own, weight in self.views:
            here = weight[:, :, layer][own.boxes[label]].astype(np.float32)
            if not here.any():
                continue
            there = [own.at(label, q * self.n + self.n // 2) for q in far]
            departs = np.clip(own.at(label, layer), -limit, limit)
            for w, f in zip(share, there, strict=True):
                departs = departs - w * np.clip(f, -limit, limit)
            total, known = total + here * departs, known + here
        return total / np.maximum(known, 1) if self.views else 0.0

    def itself(self, label: int, layer: int, limit: float) -> tuple[np.ndarray, np.ndarray]:
        """The first view's own signed distance at one output slice, and where the view reaches."""
        own, weight = self.views[0]
        return np.clip(own.at(label, layer), -limit, limit), weight[:, :, layer][own.boxes[label]]

    def forget_before(self, layer: int) -> None:
        for own, _ in self.views:
            own.forget_before(layer)


class _Claims:
    """Which label has the largest positive value at each voxel between two slices.

    ``limit``: also keep the largest value where none is positive, down to minus this.
    """

    def __init__(self, shape: tuple[int, ...], dtype, limit: float | None = None) -> None:
        self.best = np.zeros(shape, dtype=np.float32)
        self.won = np.zeros(shape, dtype=dtype)
        self.top, self.second = (
            None if limit is None else np.full(shape, -limit, dtype=np.float32) for _ in range(2)
        )

    def add(self, layer: int, box, label: int, value: np.ndarray) -> None:
        best = self.best[layer][box]
        better = value > best
        best[better] = value[better]
        self.won[layer][box][better] = label
        if self.top is not None:
            top, second = self.top[layer][box], self.second[layer][box]
            np.maximum(second, np.minimum(top, value), out=second)
            np.maximum(top, value, out=top)

    def distance(self) -> np.ndarray:
        """To the outline of whatever holds the voxel, in mm, never negative."""
        return to_the_border(self.top, self.second)


class _Fields:
    """Limited signed distances per label and slice, computed once and dropped when passed.

    ``limits``: in millimetres, one for all labels or one each.
    """

    def __init__(
        self, slices: np.ndarray, pitch, limits: float | dict[int, float], near=None
    ) -> None:
        self.slices, self.pitch, self.near = slices, pitch, near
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
            box = self.boxes[label]
            mask = self.slices[:, :, k][box] == label
            near = None if self.near is None else self.near[:, :, k][box]
            self._kept[label, k] = _signed_distance(mask, self.pitch, self.limits[label], near)
        return self._kept[label, k]

    def forget_before(self, k: int) -> None:
        self._kept = {key: f for key, f in self._kept.items() if key[1] >= k}


def _signed_distance(mask: np.ndarray, pitch, limit: float, near=None) -> np.ndarray:
    """Millimetres to the outline, positive inside, limited to +-``limit``.

    The edge of the image is not an outline. The outline runs between pixel centres, hence the
    half pixel; it only has to be the same on both sides. ``near`` says for each pixel how far it
    is from the outline; the one across the outline then decides instead of the half pixel.
    """
    if not mask.any() or mask.all():
        return np.full(mask.shape, limit if mask.any() else -limit, dtype=np.float32)
    if near is not None:
        out = np.empty(mask.shape, np.float32)
        for side, sign in ((mask, 1), (~mask, -1)):
            far, at = ndimage.distance_transform_edt(side, sampling=pitch, return_indices=True)
            # Never zero: the side a pixel is on is a measured fact.
            out[side] = sign * np.maximum(far - near[tuple(at)], 0.02 * far)[side]
        return np.clip(out, -limit, limit)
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
    outline_path: str | Path | None = None,
    others: Sequence[SideView] = (),
    model_view: SideView | None = None,
    model_view_for: Collection[int] = (),
    model_view_as_is_for: Collection[int] = (),
    model_view_holds: Mapping[int, int] | None = None,
) -> InterpolationRecord:
    """The stage as a file-to-file step: ``labels.nii.gz`` and ``interpolation.json``, and
    ``outline.nii.gz`` when ``outline_path`` (``refine_files``) says where the outlines run."""
    for path in (labels_path, outline_path):
        if path is not None and sidecar_path(path).exists():
            verify_sidecar(path)
    done = interpolate_labels(
        load_nifti(labels_path),
        target_spacing_mm=target_spacing_mm,
        method=method,
        choose_reach=choose_reach,
        usual_reach_for=usual_reach_for,
        outline=None if outline_path is None else load_nifti(outline_path),
        others=others,
        model_view=model_view,
        model_view_for=model_view_for,
        model_view_as_is_for=model_view_as_is_for,
        model_view_holds=model_view_holds,
    )
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    save_nifti(done.volume, out / "labels.nii.gz")
    write_sidecar(out / "labels.nii.gz")
    if done.outline is not None:
        save_nifti(done.outline.with_data(done.outline.data.astype(np.float32)), out / OUTLINE_NAME)
        write_sidecar(out / OUTLINE_NAME)
    done.record.save(out / "interpolation.json")
    write_sidecar(out / "interpolation.json")
    return done.record
