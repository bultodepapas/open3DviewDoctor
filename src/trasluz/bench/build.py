"""A recipe to surfaces, with the pipeline's own functions."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy.spatial import cKDTree

from trasluz.core.structures import Structure, StructureTable
from trasluz.core.volume import Volume
from trasluz.fuse.view import side_view
from trasluz.mesh import DisplayParameters, TriangleMesh, build_meshes
from trasluz.prepare import filled_grid, interpolate_labels, needs_filling
from trasluz.prepare.records import SideView, StructureFill
from trasluz.prepare.refine import RefineParameters, StructureRefine, can_refine, refine_labels
from trasluz.verify.image_edges import NEAR_SLICE, outline_points
from trasluz.verify.roundtrip import check_roundtrips

from .case import Case
from .recipe import Recipe

#: The grid between the slices, in mm.
FILL_MM = 1.0
#: A series counts with its weight (1 on a slice, 0.7 halfway to the next) to this power.
SHARP = 8
#: With ``every_series``: on the slices of the home series the surface lies within this of the
#: outline there (95 %), or within a pixel where pixels are larger. A choice.
ON_SLICE_MM = 1.0


@dataclass(frozen=True)
class Built:
    recipe: Recipe
    meshes: dict[int, TriangleMesh]
    """By label, points in the LPS millimetres of the home series."""
    fits_labels: dict[int, bool]
    """Gate 5: the surface gives back the outlines it was made from."""
    used: tuple[str, ...]
    """Series that had a part in the surfaces: home first."""
    not_used: dict[str, str] = field(default_factory=dict)
    """A series that was asked for and left out, with the reason."""
    by_half: tuple[str, ...] = ()
    """Helping series that gave only every second slice, so that the others can judge."""
    fill: dict[int, StructureFill] = field(default_factory=dict)
    refine: dict[int, StructureRefine] = field(default_factory=dict)


def _table(labels: list[int]) -> StructureTable:
    names = {"clinical_name": "s", "name_en": "s", "name_es": "s", "model": "-"}
    return StructureTable(structures=[Structure(label=v, key=f"s{v}", **names) for v in labels])


def _weights(case: Case, recipe: Recipe) -> RefineParameters:
    return RefineParameters(
        reach_voxels=recipe.reach_mm / case.model_mm,
        blur_pixels=recipe.blur_px,
        gain=recipe.image_weight,
        prior=recipe.stay_weight,
        together=recipe.together,
        edge=recipe.edge,
    )


def _every_series(start: Volume, outline: Volume | None, others: list[SideView]) -> tuple[Volume, Volume]:
    """Between the slices of the home series every series decides in the measure of how near its
    own slices are. On its own slices the home series stays as it is."""
    grid = filled_grid(start, FILL_MM)
    views = [side_view(start, outline, np.eye(4), grid, FILL_MM), *others]
    n = np.array(grid.shape) // start.shape
    middle = tuple(slice(k // 2, None, k) for k in n)
    best = np.full(grid.shape, -1e3, np.float32)
    won = np.zeros(grid.shape, start.data.dtype)
    for label in np.unique(start.data[start.data > 0]):
        total = np.zeros(grid.shape, np.float32)
        weight = np.zeros(grid.shape, np.float32)
        for view in views:
            w = view.weight.data.astype(np.float32) ** SHARP
            total += w * np.where(view.labels.data == label, view.outline.data, -view.outline.data)
            weight += w
        signed = np.where(weight > 1e-6, total / np.maximum(weight, 1e-6), -1e3)
        home = views[0]
        signed[middle] = np.where(home.labels.data == label, home.outline.data, -home.outline.data)[middle]
        better = signed > best
        best[better] = signed[better]
        won[better & (signed > 0)] = label
    won[middle] = start.data
    return grid.with_data(won), grid.with_data(np.maximum(np.abs(best), 1e-3).astype(np.float32))


def _on_slices_mm(mesh: TriangleMesh, start: Volume, outline: Volume | None, label: int) -> float:
    """95th percentile of the distance from the surface, where it crosses a slice of the home
    series, to the outline on that slice."""
    axis = int(np.argmax(start.spacing))
    height = start.patient_to_index(mesh.points)[:, axis]
    near = np.abs(height - np.rint(height)) <= 0.5 * NEAR_SLICE
    points, _ = outline_points(start, label, outline)
    if not near.any() or not len(points):
        return float("inf")
    return float(np.percentile(cKDTree(points).query(mesh.points[near])[0], 95))


def _shown(volume: Volume, axis: int) -> Volume:
    """Every second slice, the even ones, as a stack with twice the distance between slices."""
    affine = np.array(volume.affine)
    affine[:3, axis] *= 2
    return Volume(np.ascontiguousarray(np.take(volume.data, np.arange(0, volume.shape[axis], 2), axis)), affine)


def build(case: Case, labels: list[int], recipe: Recipe, shown_only: bool = False) -> Built:
    """The structures ``labels`` of the case, made as the recipe says.

    ``shown_only``: a helping series gives only its even slices. Its odd ones then had no part in
    the surface and can judge it; a recipe that was chosen so is built again with all slices.
    """
    home = case.home
    wanted = [int(v) for v in labels if np.any(home.labels.data == v)]
    if not wanted:
        raise ValueError("none of these structures is in the home series")
    # Every structure of the case takes part, also when one is asked for: an outline is held in
    # place by its neighbours, and a structure made alone grows into the room they would take.
    present = sorted({int(v) for v in case.names if np.any(home.labels.data == v)} | set(wanted))
    start, outline, model_mm = home.only(present), None, case.model_mm
    weights = _weights(case, recipe)
    refined: dict[int, StructureRefine] = {}
    trace = recipe.outline == "image" and can_refine(home.image, case.model_mm)
    if trace:
        done = refine_labels(home.image, start, case.model_mm, weights)
        start, outline, model_mm = done.labels, done.outline, None
        refined = {r.label: r for r in done.record.structures}
    filled, fills, left = None, {}, {}
    outline_home = outline
    used, halves = [home.id], []
    if needs_filling(start, 1.25 * FILL_MM):
        others = []
        for view_id in recipe.views:
            if view_id == home.id:
                continue
            view, found = case.view(view_id), case.moved(view_id)
            if not found.accepted:
                left[view_id] = found.reason
                continue
            own, near, image = view.only(present), None, view.image
            if shown_only and own.shape[view.axis] >= 4:
                own, image = _shown(own, view.axis), _shown(image, view.axis)
                halves.append(view_id)
            if not np.any(own.data):
                left[view_id] = "structure_not_in_series"
                continue
            if trace and can_refine(image, case.model_mm):
                fine = refine_labels(image, own, case.model_mm, weights)
                own, near = fine.labels, fine.outline
            others.append(side_view(own, near, found.matrix, filled_grid(start, FILL_MM), FILL_MM))
            used.append(view_id)
        if recipe.between == "every_series" and others:
            filled, outline = _every_series(start, outline, others)
        else:
            got = interpolate_labels(start, target_spacing_mm=FILL_MM, outline=outline, others=others)
            filled, outline = got.volume, got.outline
            fills = {f.label: f for f in got.record.structures}
    display = DisplayParameters(model_resolution_mm=model_mm, outline_iterations=recipe.smooth)
    made = build_meshes(start, _table(present), display, filled=filled, outline=outline).meshes
    gate = check_roundtrips(
        {k: (m.display, m.structure.label) for k, m in made.items()}, start, model_resolution_mm=model_mm
    )
    fits = {made[k].structure.label: bool(g.passed) for k, g in gate.items()}
    if recipe.between == "every_series" and len(used) > 1:
        # Gate 5 takes a thick voxel for the truth through all of its thickness. A surface that
        # another series shaped between the slices is held to the slices themselves instead.
        for k, g in gate.items():
            label = made[k].structure.label
            sound = all(x.outcome.name != "FAIL" for x in g.gates if not x.check.startswith("mesh_deviation"))
            fits[label] = sound and _on_slices_mm(made[k].display, start, outline_home, label) <= max(
                ON_SLICE_MM, float(np.sort(start.spacing)[1])
            )
    return Built(
        recipe=recipe,
        meshes={m.structure.label: m.display for m in made.values() if m.structure.label in wanted},
        fits_labels={label: fit for label, fit in fits.items() if label in wanted},
        used=tuple(used),
        not_used=left,
        by_half=tuple(v for v in halves if v in used),
        fill={label: f for label, f in fills.items() if label in wanted},
        refine={label: r for label, r in refined.items() if label in wanted},
    )
