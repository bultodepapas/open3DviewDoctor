"""The numbers of a part that was inferred: anatomy inside the scan that the images do not confirm.

Nothing here decides anything; ``rules.py`` holds the limits. Three questions are answered:

    where it lies      against the label map around its structure and the measured surface
    what images say    whether the pictures inside the part look like the structure or like what is
                       around it, on the slices that cut it, and in any other series that covers it
    who agrees         how much of it the other bases would put there too (``Basis.agrees``)

The picture is a weak witness on MR: cortical bone, ligament, air and flowing blood can all be dark,
and marrow and fat both bright. It helps where a whole process is missing, and hardly at the thin pieces
that a real segmentation misses (docs/modeller.md, "Inferred parts"). It can refuse a part; it never
confirms one.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
from scipy import ndimage

from trasluz.core.hashing import sha256_file
from trasluz.core.volume import Volume, load_nifti
from trasluz.mesh import TriangleMesh, mesh_stats
from trasluz.mesh.distance import surface_samples
from trasluz.mesh.voxelise import revoxelise

from .evidence import slices_last
from .measures import Numbers, _shells, crossing_triangles, signed_change
from .records import Basis
from .room import Room
from .rundir import RunFolder

#: Millimetres between the places at which a part's surface is measured.
SAMPLE_MM = 1.0
#: Pixels of a part, on slices, below which the pictures say nothing about it.
MIN_PIXELS = 10
#: Pixels of the structure and of its surroundings that a comparison needs.
MIN_COMPARED = 50
#: Grey values are compared in this many classes, each holding the same number of pixels.
CLASSES = 16
#: How far around a part the structure and the surroundings are looked at, in mm.
OWN_MM, AROUND_MM = 25.0, 12.0
#: Share of a part that another series must cover before it is asked.
COVERED = 0.5


# -- where it lies ------------------------------------------------------------


def place_numbers(
    mesh: TriangleMesh, room: Room, measured: TriangleMesh, pixel_mm: float, interval_mm: float
) -> Numbers:
    """Attached to its own structure, out of every other one, within the images, and how large."""
    stats = mesh_stats(mesh)
    out: Numbers = {
        "pixel_mm": pixel_mm,
        "interval_mm": interval_mm,
        "triangles": stats.n_triangles,
        "watertight": stats.watertight,
        "faces_outward": stats.signed_volume_mm3 > 0,
        "crossing_triangles": crossing_triangles(mesh),
        "shells": _shells(mesh)[0],
    }
    if not stats.watertight or stats.signed_volume_mm3 <= 0:
        return out
    grid = room.labels
    points, _ = surface_samples(mesh, SAMPLE_MM)
    points = np.concatenate([points, mesh.points])
    away = signed_change(points, measured)
    index = grid.patient_to_index(points)
    beyond = np.maximum(-0.5 - index, index - (np.array(grid.shape) - 0.5)) * grid.spacing
    free = ndimage.map_coordinates(room.free_mm(), index.T, order=1, mode="nearest")
    held = revoxelise(mesh, grid)
    new = _outside_volume(mesh, measured)
    out |= {
        "gap_to_own_mm": float(max(away.min(), 0.0)),
        "into_own_mm": float(max(-away.min(), 0.0)),
        "reach_mm": float(max(away.max(), 0.0)),
        "into_other_px": float(max(-free.min(), 0.0)) / pixel_mm,
        "on_other_pct": 100 * float((held & room.taken).sum()) / max(int(held.sum()), 1),
        "outside_images_mm": float(max(beyond.max(), 0.0)),
        "added_volume_mm3": new,
        "volume_share_pct": 100 * new / max(mesh_stats(measured).signed_volume_mm3, 1e-9),
    }
    return out


def _cells(*meshes: TriangleMesh) -> tuple[Volume, list[np.ndarray]]:
    """The first mesh and the others in cubic cells of 1 mm around the first."""
    low = np.floor(meshes[0].points.min(axis=0)) - 1
    size = np.ceil(meshes[0].points.max(axis=0) - low).astype(int) + 2
    affine = np.eye(4)
    affine[:3, 3] = low + 0.123  # so that no corner of a mesh lies on a line between cells
    grid = Volume(np.zeros(size, dtype=bool), affine)
    return grid, [revoxelise(m, grid) for m in meshes]


def _outside_volume(mesh: TriangleMesh, measured: TriangleMesh) -> float:
    _, (part, own) = _cells(mesh, measured)
    return float((part & ~own).sum())


def beside_numbers(
    mesh: TriangleMesh, measured: TriangleMesh, same: Sequence[TriangleMesh],
    others: Sequence[TriangleMesh],
) -> Numbers:
    """Against the inferred parts that are there already: ``same`` of its own structure, ``others``
    of the rest. Overlap in per cent of this part; volume of all of its structure's together."""
    near = [m for m in (*same, *others) if _boxes_meet(mesh, m)]
    taken = 0.0
    if near:
        _, (part, own, *rest) = _cells(mesh, measured, *near)
        new = part & ~own
        taken = 100 * float((new & np.any(rest, axis=0)).sum()) / max(int(new.sum()), 1)
    whole = _outside_volume(mesh, measured) + sum(_outside_volume(m, measured) for m in same)
    return {
        "already_inferred_pct": taken,
        "all_inferred_pct": 100 * whole / max(mesh_stats(measured).signed_volume_mm3, 1e-9),
    }  # fmt: skip


def _boxes_meet(a: TriangleMesh, b: TriangleMesh) -> bool:
    return bool(
        (a.points.min(axis=0) <= b.points.max(axis=0)).all()
        and (b.points.min(axis=0) <= a.points.max(axis=0)).all()
    )


# -- what the images say ------------------------------------------------------


def _near(mask: np.ndarray, spacing: Sequence[float]) -> np.ndarray:
    """Distance to the nearest voxel of a mask on the same slice, in mm; far where there is none."""
    out = np.full(mask.shape, 1e4)
    for k in np.flatnonzero(mask.any(axis=(0, 1))):
        out[:, :, k] = ndimage.distance_transform_edt(~mask[:, :, k], sampling=spacing[:2])
    return out


def _crop(volume: Volume, low: np.ndarray, high: np.ndarray) -> Volume:
    affine = volume.affine.copy()
    affine[:3, 3] = volume.index_to_patient(low)
    return Volume(volume.data[tuple(slice(a, b) for a, b in zip(low, high, strict=True))], affine)


def picture_numbers(mesh: TriangleMesh, image: Volume, labels: Volume, label: int) -> Numbers:
    """Whether the inside of a part looks like its structure (0) or like the surroundings (1).

    ``image`` and ``labels`` share a grid, slice axis last. Three groups of pixels are compared: the
    inside of the structure near the part, what lies around the part and belongs to no structure, and
    the inside of the part where it is neither. ``unlike`` is where the part's grey values stand
    between the two groups, by the likelihood of each value in either. Above 1: less like the
    structure than the surroundings are. ``slices_cut`` 0: no slice tells anything.
    """
    index = labels.patient_to_index(mesh.points)
    more = np.ceil(OWN_MM / np.array(labels.spacing)).astype(int) + 1
    low = np.maximum(np.floor(index.min(axis=0)).astype(int) - more, 0)
    high = np.minimum(np.ceil(index.max(axis=0)).astype(int) + more + 1, labels.shape)
    silent: Numbers = {"slices_cut": 0}
    if (high <= low).any():
        return silent
    table, picture = _crop(labels, low, high), _crop(image, low, high).data.astype(np.float32)
    held = revoxelise(mesh, table)
    own = table.data == label
    taken = (table.data != 0) & ~own
    part = held & ~own & ~taken
    if part.sum() < MIN_PIXELS or not own.any():
        return silent
    spacing = table.spacing
    pixel = max(spacing[:2])
    to_part = ndimage.distance_transform_edt(~part, sampling=spacing)
    to_own = ndimage.distance_transform_edt(~own, sampling=spacing)
    to_taken = ndimage.distance_transform_edt(~taken, sampling=spacing) if taken.any() else np.full(own.shape, 1e4)
    inside_own = own & (_near(~own, spacing) > 1.5 * pixel) & (to_part < OWN_MM)
    around = ~own & ~taken & (to_own > 1.5) & (to_part > 1.5) & (to_part < AROUND_MM) & (to_taken > 1)
    core = part & (_near(~(part | own), spacing) > pixel) & (to_own > pixel)
    if core.sum() < MIN_PIXELS:
        core = part
    ours, theirs, mine = picture[inside_own], picture[around], picture[core]
    if min(len(ours), len(theirs)) < MIN_COMPARED:
        return silent
    edges = np.quantile(np.concatenate([ours, theirs]), np.linspace(0, 1, CLASSES + 1)[1:-1])

    def shares(values: np.ndarray) -> np.ndarray:
        count = np.bincount(np.searchsorted(edges, values), minlength=CLASSES) + 1
        return count / count.sum()

    ratio = np.log(shares(ours) / shares(theirs))
    of_own, of_around = float(shares(ours) @ ratio), float(shares(theirs) @ ratio)
    told_apart = of_own - of_around
    if told_apart <= 1e-6:
        return silent
    value = float(ratio[np.searchsorted(edges, mine)].mean())
    return {
        "slices_cut": int(part.any(axis=(0, 1)).sum()),
        "pixels_compared": int(core.sum()),
        "unlike": max((of_own - value) / told_apart, 0.0),
        # How far apart the two groups are at all: near 0 the pictures can tell nothing.
        "contrast": told_apart,
    }


# -- other series of the study --------------------------------------------------


@dataclass(frozen=True)
class Other:
    """Another series of the study, registered to the one the model was built from."""

    image: Volume
    labels: Volume
    matrix: np.ndarray
    """4x4, LPS mm: from a point of the model to the same tissue in this series."""


def _thick_axis(volume: Volume) -> int:
    spacing = np.array(volume.spacing)
    return int(np.flatnonzero(spacing > 0.99 * spacing.max())[-1])


def other_series(run: RunFolder) -> list[Other]:
    """The series that the fusion of this run accepted. Empty: there are none, or no images."""
    path = run.path / "fuse" / "fuse.json"
    if not path.is_file() or run.image() is None:
        return []
    return _registered(str(run.path), sha256_file(path), run.labels_sha256)


@lru_cache(maxsize=4)
def _registered(folder: str, _fuse: str, _labels: str) -> list[Other]:
    # The record of the fusion does not hold the matrix. The registration gives the same one again.
    from trasluz.fuse.companions import FuseRecord
    from trasluz.fuse.register import register
    from trasluz.fuse.stage import read_stack
    from trasluz.ingest.records import StudyRecord

    run, found = RunFolder(Path(folder)), []
    record = FuseRecord.model_validate_json(
        (run.path / "fuse/fuse.json").read_text(encoding="utf-8")
    )
    study, image = StudyRecord.load(run.path / "ingest/study.json"), run.image()
    for s in record.series:
        drawn = run.path / "fuse" / s.stack_id / "labels.nii.gz"
        if not s.used or not drawn.is_file():
            continue
        second, labels = read_stack(study, s.stack_id, run.path / "ingest"), load_nifti(drawn)
        where = register(image, second, run.labels.data > 0)
        if not where.accepted or not second.same_grid(labels):
            continue
        axis = _thick_axis(second)
        found.append(Other(slices_last(second, axis), slices_last(labels, axis), where.matrix))
    return found


def other_numbers(mesh: TriangleMesh, others: Sequence[Other], label: int) -> Numbers:
    """The same comparison in every other series that covers the part, and what its outlines say.

    ``other_unlike`` is the largest of the series, ``other_outline_pct`` the most of the part that
    lies in this structure as one of them was outlined on its own.
    """
    asked, unlike, on_outline = 0, [], [0.0]
    for o in others:
        there = TriangleMesh(mesh.points @ o.matrix[:3, :3].T + o.matrix[:3, 3], mesh.triangles)
        index = o.labels.patient_to_index(there.points)
        inside = ((index > -0.5) & (index < np.array(o.labels.shape) - 0.5)).all(axis=1).mean()
        held = revoxelise(there, o.labels)
        if inside < COVERED or held.sum() < MIN_PIXELS:
            continue
        said = o.labels.data[held]
        own = 100 * float((said == label).mean())
        found = picture_numbers(there, o.image, o.labels, label)
        # What one series outlines as this structure is not judged by its grey values again.
        if own >= 50:
            on_outline.append(own)
        elif "unlike" in found:
            unlike.append(found["unlike"])
        elif not own:
            continue
        asked += 1
    out: Numbers = {"other_series": asked}
    if asked:
        out["other_outline_pct"] = max(on_outline)
    if unlike:
        out["other_unlike"] = max(unlike)
    return out


# -- who agrees -----------------------------------------------------------------


def agreement_numbers(basis: Basis) -> Numbers:
    """How much of the part the two bases that agree best would NOT put there, in per cent."""
    others = sorted((s for name, s in basis.agrees.items() if name != basis.taken_from), reverse=True)
    out: Numbers = {"bases_asked": len(others)}
    if others:
        out["first_disagrees_pct"] = 100 - others[0]
    if len(others) > 1:
        out["second_disagrees_pct"] = 100 - others[1]
    return out


def inferred_numbers(
    run: RunFolder,
    key: str,
    mesh: TriangleMesh,
    basis: Basis,
    image: Volume | None,
    *,
    same: Sequence[TriangleMesh] = (),
    others: Sequence[TriangleMesh] = (),
) -> Numbers:
    """Everything ``rules.py`` needs to know about an inferred part."""
    evidence, measured, label = run.evidence(key), run.measured(key), run.structure(key).label
    room = Room.of(run.labels, label, run.slice_axis)
    out = place_numbers(mesh, room, measured, evidence.pixel_mm, evidence.interval_mm)
    if "gap_to_own_mm" not in out:
        return out  # an open or inverted surface: nothing else could be measured
    out |= beside_numbers(mesh, measured, same, others) | agreement_numbers(basis)
    if basis.residual_mm is not None:
        out["residual_mm"] = basis.residual_mm
    if image is None:
        return out | {"slices_cut": 0}
    out |= picture_numbers(
        mesh, slices_last(image, run.slice_axis), slices_last(run.labels, run.slice_axis), label
    )
    return out | other_numbers(mesh, other_series(run), label)
