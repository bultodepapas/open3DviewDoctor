"""How well a way of filling the gaps predicts slices it was not shown.

Every second slice is taken away, the structure is built from the rest, and its cross-section at
each missing slice is compared with the outline that was measured there. That needs no truth from
elsewhere and no opinion: the scan itself is the judge. The gaps are twice as long as in the real
scan, so the numbers are larger than the real error. They serve to compare two ways on the same
structure, never as a statement of accuracy.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from trasluz.core.structures import Structure, StructureTable
from trasluz.core.volume import Volume
from trasluz.mesh import DisplayParameters, TriangleMesh, build_meshes, mesh_stats
from trasluz.prepare import interpolate_labels, needs_filling

from .evidence import Evidence

PHASES = (0, 1)
MIN_SLICES = 5


@dataclass(frozen=True)
class Score:
    """Mean distance between the outlines at the hidden slices, in mm, over ``slices`` slices."""

    error_mm: float
    slices: int


def hidden_slices(e: Evidence, phase: int) -> np.ndarray:
    """Slices taken away in this case that have a given slice of the scan on both sides."""
    first, last = e.scan_ends
    k = np.arange(max(first, 0) + 1, min(last, e.mask.shape[2] - 1))
    k = k[k % 2 != phase]
    shown = e.mask.data.any(axis=(0, 1))
    return k[shown[k - 1] | shown[k + 1] | shown[k]]


def outline_length_mm(section: np.ndarray, pitch: tuple[float, float]) -> float:
    """Length of the outline of a slice, corrected for the steps of the pixels."""
    rows = np.abs(np.diff(np.pad(section, 1).astype(int), axis=0)).sum() * pitch[1]
    cols = np.abs(np.diff(np.pad(section, 1).astype(int), axis=1)).sum() * pitch[0]
    # A smooth closed curve crosses the lines of a grid 4 / pi times its length.
    return float(rows + cols) * np.pi / 4


def _length_within(section: np.ndarray, region: np.ndarray, pitch: tuple[float, float]) -> float:
    """As ``outline_length_mm``, of the outline's pixels that belong to a region."""
    total = 0.0
    for axis, step in ((0, pitch[1]), (1, pitch[0])):
        s, r = np.moveaxis(np.pad(section, 1), axis, 0), np.moveaxis(np.pad(region, 1), axis, 0)
        edge = s[1:] != s[:-1]
        total += float((edge & np.where(s[1:], r[1:], r[:-1])).sum()) * step
    return total * np.pi / 4


#: Hidden slices in each case that must show a region, and length of its outline on each, in mm.
MIN_REGION_SLICES, MIN_REGION_MM = 2, 5.0


def region_scores(
    mesh: TriangleMesh, e: Evidence, phase: int, regions: dict[str, np.ndarray]
) -> dict[str, Score]:
    """The same comparison within each region of the structure (``regions.py``). A region that too few
    of the hidden slices show is left out."""
    stats = mesh_stats(mesh)
    if not stats.watertight or stats.signed_volume_mm3 <= 0:
        return {}
    wrong, pitch, out = e.filled_voxels(mesh) != e.mask.data, e.mask.spacing[:2], {}
    for name, where in regions.items():
        area = length = 0.0
        shown = 0
        for k in hidden_slices(e, phase):
            here = _length_within(e.mask.data[:, :, k], where[:, :, k], pitch)
            shown += here >= MIN_REGION_MM
            length += here
            area += float((wrong[:, :, k] & where[:, :, k]).sum()) * pitch[0] * pitch[1]
        if shown >= MIN_REGION_SLICES:
            out[name] = Score(area / length, shown)
    return out


def region_totals(scores: list[dict[str, Score]]) -> dict[str, Score]:
    """Both cases together, of the regions that both could judge."""
    names = [n for n in scores[0] if all(n in s for s in scores)] if scores else []
    return {n: found for n in names if (found := total([s[n] for s in scores]))}


def score(mesh: TriangleMesh, e: Evidence, phase: int) -> Score | None:
    """None when the mesh is not closed or no slice was hidden inside the structure."""
    hidden = hidden_slices(e, phase)
    stats = mesh_stats(mesh)
    if not len(hidden) or not stats.watertight or stats.signed_volume_mm3 <= 0:
        return None
    held = e.filled_voxels(mesh)
    pitch = e.mask.spacing[:2]
    area = length = 0.0
    for k in hidden:
        area += float((held[:, :, k] != e.mask.data[:, :, k]).sum()) * pitch[0] * pitch[1]
        length += outline_length_mm(e.mask.data[:, :, k], pitch)
    return Score(area / length, len(hidden)) if length else None


def total(scores: list[Score | None]) -> Score | None:
    """Both cases together. None if one of them has no result: half an answer would mislead."""
    if any(s is None for s in scores):
        return None
    count = sum(s.slices for s in scores)
    return Score(sum(s.error_mm * s.slices for s in scores) / count, count)


def given_labels(e: Evidence, phase: int) -> Volume:
    """The slices that are left, as a scan of their own."""
    first, last = max(e.scan_ends[0], 0), min(e.scan_ends[1], e.mask.shape[2] - 1)
    start = first + (phase - first) % 2
    affine = e.mask.affine.copy()
    affine[:3, 3] = e.mask.index_to_patient([0, 0, start])
    affine[:3, 2] *= 2
    return Volume(e.mask.data[:, :, start : last + 1 : 2].astype(np.uint8), affine)


def pipeline_surface(
    e: Evidence,
    phase: int,
    model_resolution_mm: float | None,
    fill_to_mm: float = 1.0,
    reach: float | None = None,
) -> TriangleMesh | None:
    """What the pipeline itself would have built from the slices that are left.

    ``reach``: the one the run used for this structure. It was chosen with every slice in view.
    Half of the slices are often too few to choose it again, and the comparison would then be with
    a weaker way than the one the model was built with. None: choose from the slices that are left.
    """
    labels = given_labels(e, phase)
    if not labels.data.any():
        return None
    row = Structure(label=1, key="s", clinical_name="s", name_en="s", name_es="s", model="-")
    filled = None
    if needs_filling(labels, 1.25):
        filled = interpolate_labels(
            labels, target_spacing_mm=fill_to_mm, reaches=None if reach is None else {1: reach}
        ).volume
    built = build_meshes(
        labels,
        StructureTable(structures=[row]),
        DisplayParameters(model_resolution_mm=model_resolution_mm),
        filled=filled,
    )
    return built.meshes["s"].display if built.meshes else None


def compare(e: Evidence, build: Callable[[int], TriangleMesh | None]) -> Score | None:
    return compare_regions(e, build, {})[0]


def compare_regions(
    e: Evidence, build: Callable[[int], TriangleMesh | None], regions: dict[str, np.ndarray]
) -> tuple[Score | None, dict[str, Score]]:
    """The whole structure, and each of its regions."""
    if len(e.slices) < MIN_SLICES:
        return None, {}
    made = [build(phase) for phase in PHASES]
    whole = total([None if m is None else score(m, e, p) for p, m in zip(PHASES, made, strict=True)])
    if whole is None or not regions:
        return whole, {}
    return whole, region_totals(
        [region_scores(m, e, p, regions) for p, m in zip(PHASES, made, strict=True)]
    )
