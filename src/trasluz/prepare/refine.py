"""Outlines at the resolution of the image instead of the resolution of the model.

A segmentation model works on a grid of its own, usually 1.5 mm, and its labels are copied to the
finer pixels of the scan. In a slice with pixels of 0.3 to 0.7 mm the outline is then a staircase
that the image does not show. Here each outline is moved to where the image has its edge.

The rule, for one structure
---------------------------
1. The model's steps are removed by a blur of less than one of its voxels.
2. At every place of the outline the image is read along the normal, up to ``reach`` either way.
3. **Which way the edge goes** (brighter or darker outside) is read off the neighbourhood. An edge
   that goes the other way belongs to something else and does not count.
4. The outline moves to the steepest place, weighed against the distance from the model's outline
   and against how far its neighbours move. Where the image is flat nothing pulls, and the model's
   outline stays.
5. The outline is moved as one sheet: it cannot break up, and nothing appears away from it.
6. What a whole neighbourhood of about 20 mm moves in common is taken back (``balance``). Where a
   structure ends on average is what the model learned from people: marrow or cortex, inside or
   outside the bright rim. The image decides the detail around that.

Some outlines stay as the model drew them (``left_as_drawn``): those for which moving them to the
image's edges was measured not to help.

Only axes on which the image is finer than the model are treated. Slices farther apart than the
model's voxels are solved one by one: nothing is said about the space between them.

Deterministic. Measured in experiments/thick-slice/README.md.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field
from scipy import ndimage

from trasluz.core.hashing import sidecar_path, verify_sidecar, write_sidecar
from trasluz.core.structures import StructureTable
from trasluz.core.volume import Volume, load_nifti, save_nifti

from .interpolate import OUTLINE_NAME, to_the_border

__all__ = [
    "RefineParameters",
    "RefineRecord",
    "Refined",
    "StructureRefine",
    "can_refine",
    "left_as_drawn",
    "outline_field",
    "refine_files",
    "refine_labels",
]

#: A place counts as lying on an edge of the image when the edge there is at least this strong,
#: against the usual one around it.
EDGE_FOUND = 0.5
#: A model with a finer grid of its own. A second series of the same patients agreed better with its
#: bones once they were refined, but not with its discs, canal and cord
#: (experiments/thick-slice/README.md).
SPINE_MODEL = "TotalSpineSeg"
#: On MR the back muscles and the iliopsoas came out no nearer to any reference when moved, and less
#: even from slice to slice. Not measured for other muscles, nor on CT.
MR_MUSCLES = ("autochthon_", "iliopsoas_")
#: The steps in the outlines that are kept: the grid of that model.
KEPT_STEP_MM = 1.0


@dataclass(frozen=True)
class RefineParameters:
    """Lengths in millimetres unless the name says otherwise; the weights have no unit."""

    reach_voxels: float = 1.0  #: how far an outline may move, in voxels of the model
    unstair: float = 0.4  #: blur that removes the model's steps, in voxels of the model
    blur_pixels: float = 1.0  #: blur of the image before it is read
    around: float = 10.0  #: the neighbourhood that says which way an edge goes
    gain: float = 4.0  #: weight of the image
    prior: float = 2.0  #: weight of the distance from the model's outline
    together: float = 2.0  #: weight of moving like the neighbours
    neighbours: float = 1.0  #: how far a neighbour is
    balance: float = 1.0  #: share of the movement common to a neighbourhood that is taken back
    steps: int = 12
    edge: Literal["read", "brighter_outside", "darker_outside"] = "read"
    """Which way the edge goes: read from the neighbourhood, or said by the caller."""


@dataclass(frozen=True)
class OutlineField:
    distance: np.ndarray
    """Signed distance to the refined outline in mm, positive inside; exact only near it."""
    start: np.ndarray
    """The same for the outline the model gave, without its steps."""
    nodes: np.ndarray
    """Flat indices of the voxels next to the outline."""
    moved: np.ndarray
    """Per node: how far the outline moved outwards, in mm."""
    edge: np.ndarray
    """Per node: strength of the image's edge there, against the usual one around it."""


def subpixel_distance(field: np.ndarray, spacing: np.ndarray, flat: np.ndarray) -> np.ndarray:
    """Signed distance in mm to the 0 level of ``field``, positive where the field is.

    Within the slices when only two axes are ``flat``. The distance of the voxels next to the level
    comes from the field itself, that of the others from the nearest voxel across it.
    """
    inside = field > 0
    if inside.all() or not inside.any():
        return np.full(field.shape, 1e3 if inside.all() else -1e3, np.float32)
    slope = 1e-12
    for axis in np.flatnonzero(flat):
        slope = slope + np.gradient(field, spacing[axis], axis=axis) ** 2
    close = np.minimum(np.abs(field) / np.sqrt(slope), spacing[flat].max()).astype(np.float32)
    sampling = np.where(flat, spacing, 1e4)
    out = np.empty(field.shape, np.float32)
    for side, sign in ((inside, 1), (~inside, -1)):
        far, at = ndimage.distance_transform_edt(side, sampling=sampling, return_indices=True)
        out[side] = sign * np.maximum(far - close[tuple(at)], 0.02 * far)[side]
    return np.clip(out, -1e3, 1e3)


def outline_field(
    image: np.ndarray,
    inside: np.ndarray,
    spacing: np.ndarray,
    model_mm: float,
    p: RefineParameters | None = None,
    keep: bool = False,
) -> OutlineField:
    """One structure in a box with room around it. ``keep``: only take the steps out."""
    p = p or RefineParameters()
    flat = spacing < 0.95 * model_mm
    reach, pixel = p.reach_voxels * model_mm, spacing[flat].min()

    def blur(a: np.ndarray, mm: float) -> np.ndarray:
        return ndimage.gaussian_filter(a.astype(np.float32), np.where(flat, mm / spacing, 0))

    share = blur(inside, p.unstair * (min(model_mm, KEPT_STEP_MM) if keep else model_mm))
    count = int(np.count_nonzero(inside))
    # The level that keeps the number of voxels: at one half, corners and thin parts would shrink.
    level = -np.partition(-share.ravel(), count - 1)[count - 1]
    level = float(np.clip(level, 0.3, 0.7))
    d = subpixel_distance(share - level, spacing, flat)
    near = np.abs(d) < 0.75 * spacing[flat].max()
    nodes = np.flatnonzero(near)
    if keep or not len(nodes):
        nodes = nodes[:0]
        return OutlineField(d, d, nodes, np.zeros(0), np.zeros(0))
    at = np.stack(np.unravel_index(nodes, d.shape), 1)

    bowl = blur(np.clip(d, -reach, reach), 0.5 * model_mm)
    normal = np.zeros((len(nodes), 3), np.float32)
    for axis in np.flatnonzero(flat):
        normal[:, axis] = -np.gradient(bowl, spacing[axis], axis=axis).ravel()[nodes]
    normal /= np.maximum(np.linalg.norm(normal, axis=1), 1e-6)[:, None]

    # The image along the normal, and how steeply it rises going outwards.
    step = max(pixel / 2, reach / 12)
    half = int(np.ceil(reach / step))
    t = np.arange(-half, half + 1) * step
    soft = blur(image, p.blur_pixels * pixel)
    foot = at + normal * d.ravel()[nodes][:, None] / spacing
    values = np.stack(
        [
            ndimage.map_coordinates(soft, (foot + normal * x / spacing).T, order=1, mode="nearest")
            for x in np.append(t - step / 2, t[-1] + step / 2)
        ],
        1,
    )
    slope = np.diff(values, axis=1) / step

    def spread(value: np.ndarray, mm: float) -> np.ndarray:
        """Mean over the outline near each node."""
        sigma = mm / spacing
        grid = np.zeros((2, *d.shape), np.float32)
        grid[0].ravel()[nodes], grid[1].ravel()[nodes] = value, 1
        a, b = (ndimage.gaussian_filter(g, sigma, truncate=3) for g in grid)
        return a.ravel()[nodes] / np.maximum(b.ravel()[nodes], 1e-6)

    close = np.exp(-((t / (0.5 * model_mm)) ** 2) / 2)
    close /= close.sum()
    mean, power = spread(slope @ close, p.around), np.sqrt(spread(slope**2 @ close, p.around))
    power = np.maximum(power, 1e-6 * (np.abs(soft).max() + 1e-6))
    side = np.clip(2 * mean / power, -1, 1)
    if p.edge != "read":
        side = np.full_like(side, 1.0 if p.edge == "brighter_outside" else -1.0)
    strength = side[:, None] * slope / power[:, None]
    cost = -p.gain * np.minimum(strength, 3) + p.prior * (t / reach) ** 2

    stay = np.zeros(len(nodes), np.float32)
    shift = stay
    for n in range(p.steps):
        weight = p.together * min(1, n / 4)
        total = cost + weight * (t - stay[:, None]) ** 2 / (2 * pixel**2)
        share = np.exp(-(total - total.min(1, keepdims=True)))
        shift = (share @ t) / share.sum(1)
        stay = spread(shift, p.neighbours)
    moved = shift - p.balance * spread(shift, 2 * p.around) if p.balance else shift
    found = strength[np.arange(len(nodes)), np.clip(np.rint(shift / step).astype(int) + half, 0, 2 * half)]

    # Carry the movement from the outline to the voxels around it.
    grid = np.zeros((2, *d.shape), np.float32)
    grid[0].ravel()[nodes], grid[1].ravel()[nodes] = moved, 1
    a, b = (blur(g, 1.0 * pixel) for g in grid)
    wide_a, wide_b = (blur(g, model_mm) for g in grid)
    push = np.where(b > 1e-3, a / np.maximum(b, 1e-3), wide_a / np.maximum(wide_b, 1e-6))
    band = np.abs(d) < reach + pixel
    return OutlineField(np.where(band, d + push, d).astype(np.float32), d, nodes, moved, found)


# -- all structures of a label map ------------------------------------------


class StructureRefine(BaseModel):
    """How one outline changed. Lengths in millimetres, over the outline on the slices."""

    model_config = ConfigDict(extra="forbid")

    label: int
    changed: bool = Field(description="False: the outline is the one the model gave.")
    moved_mean_mm: float = Field(description="Mean distance the outline moved, either way.")
    moved_p95_mm: float
    moved_out_mm: float = Field(description="Mean movement; positive is outwards.")
    on_edge_share: float | None = Field(
        description="Share of the outline where the image has an edge. Elsewhere the model's "
        "outline stays. None: the image was not asked."
    )
    volume_change_pct: float = Field(description="Against the voxels the model gave.")


class RefineRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = "0.1"
    model_resolution_mm: float
    reach_mm: float = Field(description="No outline moves farther than this.")
    parameters: dict[str, float | int | str]
    structures: list[StructureRefine]


@dataclass(frozen=True)
class Refined:
    labels: Volume
    outline: Volume
    """How far each voxel is from the outline next to it, in mm. 0: not known."""
    record: RefineRecord


def can_refine(image: Volume, model_mm: float | None) -> bool:
    """True when the image is finer than the model on at least two axes."""
    return model_mm is not None and int((np.array(image.spacing) < 0.95 * model_mm).sum()) >= 2


def left_as_drawn(table: StructureTable) -> set[int]:
    """Labels whose outline is not moved, because that was measured not to help."""
    return {
        s.label
        for s in table.structures
        if (s.model.startswith(SPINE_MODEL) and not s.key.startswith(("vertebrae_", "sacrum")))
        or ("total_mr" in s.model and s.key.startswith(MR_MUSCLES))
    }


def refine_labels(
    image: Volume,
    labels: Volume,
    model_mm: float,
    parameters: RefineParameters | None = None,
    keep: Collection[int] = (),
) -> Refined:
    """Every outline of a label map, each solved by itself, without overlaps afterwards.

    ``keep``: labels whose outline is not moved. They may still give way to a neighbour.
    """
    from trasluz.mesh.threads import in_threads

    if not image.same_grid(labels):
        raise ValueError("the label map is not on the grid of the image")
    if not can_refine(image, model_mm):
        raise ValueError("the image is not finer than the grid of the model")
    p = parameters or RefineParameters()
    spacing = np.array(labels.spacing)
    flat = spacing < 0.95 * model_mm
    reach = p.reach_voxels * model_mm
    room = np.where(flat, np.ceil((2.5 * reach + 1) / spacing), 1).astype(int)
    data = labels.data
    boxes = {}
    for value, box in enumerate(ndimage.find_objects(data.astype(np.int32)), start=1):
        if box is not None:
            boxes[value] = tuple(
                slice(max(b.start - r, 0), min(b.stop + r, n))
                for b, r, n in zip(box, room, data.shape, strict=True)
            )

    best, second = (np.full(data.shape, -1e3, np.float32) for _ in range(2))
    won = np.zeros_like(data)
    rows: dict[int, StructureRefine] = {}

    def solve(value: int):
        box = boxes[value]
        inside = data[box] == value
        return value, outline_field(image.data[box], inside, spacing, model_mm, p, value in keep)

    values = list(boxes)
    for start in range(0, len(values), 8):  # eight at a time: the fields of all need much memory
        for value, got in in_threads(solve, values[start : start + 8]):
            box = boxes[value]
            better = got.distance > best[box]
            second[box] = np.maximum(second[box], np.minimum(got.distance, best[box]))
            best[box][better] = got.distance[better]
            won[box][better & (got.distance > 0)] = value
            rows[value] = _row(value, got)
    out = np.where(best > 0, won, 0).astype(data.dtype)
    outline = to_the_border(best, second)
    outline = np.minimum(outline, 4 * spacing[flat].max()).astype(np.float16)
    _no_farther_than_the_neighbour(outline, out, spacing, flat)
    before = np.bincount(data.ravel(), minlength=max(boxes, default=0) + 1)
    after = np.bincount(out.ravel(), minlength=len(before))
    lost = [v for v in values if after[v] < 0.5 * before[v]]
    if lost:  # too small for this grid of thought: such a structure stays as the model gave it
        kept = np.isin(data, lost)
        out = np.where(kept, data, np.where(np.isin(out, lost), 0, out))
        outline[kept] = 0
        after = np.bincount(out.ravel(), minlength=len(before))
    record = RefineRecord(
        model_resolution_mm=model_mm,
        reach_mm=reach,
        parameters=dataclasses.asdict(p),
        structures=[
            rows[v].model_copy(
                update={
                    "changed": v not in lost and v not in keep,
                    "volume_change_pct": float(100 * (after[v] / before[v] - 1)),
                }
            )
            for v in values
        ],
    )
    return Refined(labels.with_data(out), labels.with_data(outline), record)


def _no_farther_than_the_neighbour(outline, labels, spacing, flat) -> None:
    """A voxel lies at most one step from the outline when the next voxel is across it."""
    for axis in np.flatnonzero(flat):
        value, away = np.moveaxis(labels, axis, 0), np.moveaxis(outline, axis, 0)  # views
        across = value[1:] != value[:-1]
        for side in (away[1:], away[:-1]):
            side[across] = np.minimum(side[across], np.float16(spacing[axis]))


def _row(value: int, got: OutlineField) -> StructureRefine:
    moved = np.abs(got.moved) if len(got.moved) else np.zeros(1)
    return StructureRefine(
        label=value,
        changed=True,
        moved_mean_mm=float(moved.mean()),
        moved_p95_mm=float(np.percentile(moved, 95)),
        moved_out_mm=float(got.moved.mean()) if len(got.moved) else 0.0,
        on_edge_share=float((got.edge > EDGE_FOUND).mean()) if len(got.edge) else None,
        volume_change_pct=0.0,
    )


# -- files ------------------------------------------------------------------


def refine_files(
    image_path: str | Path,
    labels_path: str | Path,
    out_dir: str | Path,
    model_mm: float,
    parameters: RefineParameters | None = None,
    keep: Collection[int] = (),
) -> RefineRecord:
    """The stage as a file-to-file step: ``labels.nii.gz``, ``outline.nii.gz``, ``refine.json``."""
    for path in (image_path, labels_path):
        if sidecar_path(path).exists():
            verify_sidecar(path)
    image, labels = load_nifti(image_path), load_nifti(labels_path)
    done = refine_labels(image, labels, model_mm, parameters, keep)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    save_nifti(done.labels, out / "labels.nii.gz")
    save_nifti(done.outline.with_data(done.outline.data.astype(np.float32)), out / OUTLINE_NAME)
    (out / "refine.json").write_text(done.record.model_dump_json(indent=2) + "\n", encoding="utf-8")
    for name in ("labels.nii.gz", OUTLINE_NAME, "refine.json"):
        write_sidecar(out / name)
    return done.record
