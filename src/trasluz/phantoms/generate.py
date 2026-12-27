"""Phantoms of the G0 set: image, label map, structure table and exact ground truth."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

import numpy as np

from trasluz.core.structures import Side, Structure, StructureTable
from trasluz.core.volume import Volume, save_nifti

from .grids import make_grid
from .shapes import Box, BoxUnion, Cylinder, Shell, Solid, Sphere

#: How a voxel gets its label. Image intensities use partial volume; labels do not.
LABEL_RULE = "a voxel takes the label of the solid that contains its centre (boundary included)"

BACKGROUND_INTENSITY = 0.0


@dataclass(frozen=True)
class Item:
    """One solid to draw. ``intensity`` is in arbitrary units."""

    key: str
    solid: Solid
    intensity: float
    side: Side | None = None


@dataclass(frozen=True)
class Phantom:
    name: str
    image: Volume
    labels: Volume
    table: StructureTable
    truth: dict[str, Solid]

    def mask(self, key: str) -> Volume:
        return self.labels.with_data(self.labels.data == self.table.by_key(key).label)

    def truth_record(self) -> dict:
        return {
            "phantom": self.name,
            "frame": "LPS",
            "units": "mm",
            "label_rule": LABEL_RULE,
            "structures": {
                key: {
                    **solid.describe(),
                    "volume_mm3": float(solid.volume_mm3),
                    "centroid_lps_mm": [float(c) for c in solid.centroid_lps],
                }
                for key, solid in self.truth.items()
            },
        }

    def save(self, folder: str | Path) -> None:
        """Write image.nii.gz, labels.nii.gz, structures.json and truth.json."""
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        save_nifti(self.image, folder / "image.nii.gz")
        save_nifti(self.labels, folder / "labels.nii.gz")
        self.table.save(folder / "structures.json")
        text = json.dumps(self.truth_record(), indent=2)
        (folder / "truth.json").write_text(text + "\n", encoding="utf-8")


_COLOURS = [(230, 159, 0), (86, 180, 233), (0, 158, 115), (240, 228, 66), (0, 114, 178), (213, 94, 0)]


def render(
    name: str,
    items: Sequence[Item],
    shape: Sequence[int],
    affine: np.ndarray,
    *,
    subsamples: int = 2,
) -> Phantom:
    """Draw solids that do not overlap on a grid.

    Labels follow LABEL_RULE. The image is the mean intensity over
    ``subsamples``^3 regularly spaced points in each voxel.
    """
    shape = tuple(int(n) for n in shape)
    grid = Volume(data=np.zeros(shape, dtype=np.uint16), affine=affine)
    labels = np.zeros(shape, dtype=np.uint16)
    image = np.full(shape, BACKGROUND_INTENSITY, dtype=np.float32)
    offsets = (np.arange(subsamples) + 0.5) / subsamples - 0.5
    sub = np.stack(np.meshgrid(offsets, offsets, offsets, indexing="ij"), -1).reshape(-1, 3)

    ij = np.stack(np.meshgrid(*(np.arange(n) for n in shape[:2]), indexing="ij"), -1)
    for k in range(shape[2]):
        idx = np.concatenate([ij, np.full((*shape[:2], 1), k)], axis=-1).astype(np.float64)
        centres = grid.index_to_patient(idx)
        reach = np.abs(affine[:3, :3]).sum()  # no point of a voxel is farther from its centre
        for label, item in enumerate(items, start=1):
            d = item.solid.signed_distance(centres)
            labels[:, :, k][d <= 0] = label
            near = np.abs(d) <= reach
            fraction = (d <= 0).astype(np.float32)
            if subsamples > 1 and near.any():
                pts = grid.index_to_patient(idx[near][:, None, :] + sub)
                fraction[near] = (item.solid.signed_distance(pts) <= 0).mean(axis=1)
            image[:, :, k] += fraction * (item.intensity - BACKGROUND_INTENSITY)

    table = StructureTable(
        structures=[
            Structure(
                label=n,
                key=item.key,
                clinical_name=f"phantom {item.key}".replace("_", " "),
                name_en=item.key.replace("_", " "),
                name_es=item.key.replace("_", " "),
                side=item.side,
                group="phantom",
                colour=_COLOURS[(n - 1) % len(_COLOURS)],
                model="trasluz.phantoms",
            )
            for n, item in enumerate(items, start=1)
        ]
    )
    return Phantom(
        name=name,
        image=Volume(data=image, affine=affine),
        labels=Volume(data=labels, affine=affine),
        table=table,
        truth={item.key: item.solid for item in items},
    )


def _grid_for(half_extent: Sequence[float], spacing, shape, centre, grid_options) -> tuple:
    """A shape and affine whose grid holds a patient-axes box of the given half extents (mm).

    ``grid_shift`` (mm, LPS) moves the grid but not the phantom, to place surfaces
    differently between voxel centres.
    """
    options = dict(grid_options)
    shift = np.asarray(options.pop("grid_shift", (0.0, 0.0, 0.0)), dtype=np.float64)
    if shape is None:
        inverse = np.linalg.inv(make_grid((1, 1, 1), spacing, **options)[:3, :3])
        reach = np.abs(inverse) @ (np.asarray(half_extent) + np.abs(shift))
        # Always an odd count, so that a shift changes where voxel centres fall and nothing else.
        shape = [2 * int(np.ceil(r)) + 5 for r in reach]
    return tuple(shape), make_grid(shape, spacing, centre=np.asarray(centre) + shift, **options)


def sphere(
    radius: float = 20.0,
    spacing: Sequence[float] = (1.0, 1.0, 1.0),
    *,
    centre: Sequence[float] = (0.0, 0.0, 0.0),
    shape: Sequence[int] | None = None,
    subsamples: int = 2,
    **grid_options,
) -> Phantom:
    shape, affine = _grid_for([radius] * 3, spacing, shape, centre, grid_options)
    item = Item("sphere", Sphere(tuple(centre), radius), 100.0)
    return render("sphere", [item], shape, affine, subsamples=subsamples)


def cube(
    side: float = 30.0,
    spacing: Sequence[float] = (1.0, 1.0, 1.0),
    *,
    centre: Sequence[float] = (0.0, 0.0, 0.0),
    axes: np.ndarray | None = None,
    shape: Sequence[int] | None = None,
    subsamples: int = 2,
    **grid_options,
) -> Phantom:
    """``axes`` are the cube's edge directions in LPS; the default is the patient's axes."""
    solid = Box(tuple(centre), (side,) * 3, np.eye(3) if axes is None else np.asarray(axes))
    half = np.abs(solid.axes) @ np.full(3, side / 2)
    shape, affine = _grid_for(half, spacing, shape, centre, grid_options)
    return render("cube", [Item("cube", solid, 100.0)], shape, affine, subsamples=subsamples)


def thin_plates(
    thicknesses: Sequence[float],
    spacing: Sequence[float] = (1.0, 1.0, 1.0),
    *,
    width: float = 20.0,
    gap: float = 6.0,
    centre: Sequence[float] = (0.0, 0.0, 0.0),
    subsamples: int = 2,
    **grid_options,
) -> Phantom:
    """Parallel plates, thin along the patient's left-right axis, one per thickness (mm)."""
    items, x = [], -(sum(thicknesses) + gap * (len(thicknesses) - 1)) / 2
    half = (-x, width / 2, width / 2)
    for t in thicknesses:
        c = (centre[0] + x + t / 2, centre[1], centre[2])
        items.append(Item(f"plate_{t:g}mm", Box(c, (t, width, width)), 100.0))
        x += t + gap
    shape, affine = _grid_for(half, spacing, None, centre, grid_options)
    return render("thin_plates", items, shape, affine, subsamples=subsamples)


def tubes(
    diameters: Sequence[float],
    spacing: Sequence[float] = (1.0, 1.0, 1.0),
    *,
    length: float = 30.0,
    axis: Sequence[float] = (0.0, 0.0, 1.0),
    gap: float = 6.0,
    centre: Sequence[float] = (0.0, 0.0, 0.0),
    subsamples: int = 2,
    **grid_options,
) -> Phantom:
    """Parallel solid tubes, one per diameter (mm), side by side along the patient's x axis.

    ``axis`` must not be close to x, or neighbouring tubes would overlap.
    """
    unit = np.asarray(axis, dtype=np.float64) / np.linalg.norm(axis)
    if abs(unit[0]) > 0.5:
        raise ValueError("the tube axis is too close to x: the tubes would overlap")
    items, x = [], -(sum(diameters) + gap * (len(diameters) - 1)) / 2
    half = (-x + length / 2, length / 2 + max(diameters), length / 2 + max(diameters))
    for d in diameters:
        c = (centre[0] + x + d / 2, centre[1], centre[2])
        items.append(Item(f"tube_{d:g}mm", Cylinder(c, tuple(unit), d / 2, length), 100.0))
        x += d + gap
    shape, affine = _grid_for(half, spacing, None, centre, grid_options)
    return render("tubes", items, shape, affine, subsamples=subsamples)


def nested_shells(
    radii: Sequence[float] = (8.0, 14.0, 20.0),
    spacing: Sequence[float] = (1.0, 1.0, 1.0),
    *,
    centre: Sequence[float] = (0.0, 0.0, 0.0),
    shape: Sequence[int] | None = None,
    subsamples: int = 2,
    **grid_options,
) -> Phantom:
    """A core sphere and touching shells around it, each its own structure."""
    c = tuple(centre)
    items = [Item("core", Sphere(c, radii[0]), 50.0)]
    for n, (r0, r1) in enumerate(pairwise(radii), start=1):
        items.append(Item(f"shell_{n}", Shell(c, r0, r1), 50.0 + 50.0 * n))
    shape, affine = _grid_for([radii[-1]] * 3, spacing, shape, centre, grid_options)
    return render("nested_shells", items, shape, affine, subsamples=subsamples)


def chiral_block(
    spacing: Sequence[float] = (1.0, 1.0, 1.0),
    *,
    centre: Sequence[float] = (0.0, 0.0, 0.0),
    subsamples: int = 2,
    **grid_options,
) -> Phantom:
    """A block that no rotation can turn into its mirror image, with three direction markers.

    ``block`` is a cuboid with three different edge lengths and a smaller box on
    its upper face at the right-anterior corner, so it is chiral on its own.
    ``marker_right``, ``marker_anterior`` and ``marker_superior`` sit off the
    patient's right (-x), front (-y) and head (+z) sides, clear of the block.
    """
    c = np.asarray(centre, dtype=np.float64)

    def box(offset, size) -> Box:
        return Box(tuple(float(v) for v in c + offset), size)

    block = BoxUnion((box((0, 0, 0), (40.0, 30.0, 24.0)), box((-14.0, -10.0, 16.0), (12.0, 10.0, 8.0))))
    items = [
        Item("block", block, 100.0),
        Item("marker_right", box((-32.0, 0, 0), (8.0, 8.0, 8.8)), 200.0, side="right"),
        Item("marker_anterior", box((0, -28.0, 0), (12.0, 10.0, 8.8)), 300.0),
        Item("marker_superior", box((0, 0, 34.0), (10.0, 10.0, 13.2)), 400.0),
    ]
    shape, affine = _grid_for((36.0, 33.0, 41.0), spacing, None, centre, grid_options)
    return render("chiral_block", items, shape, affine, subsamples=subsamples)
