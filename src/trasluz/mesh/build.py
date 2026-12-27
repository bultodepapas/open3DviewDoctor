"""Label map and structure table to one reference and one display mesh per structure.

Thick slices. The voxels of a scan with 5 mm slices are 5 mm tall, so the exact voxel
boundary looks like a stack of plates, and smoothing may not move it far enough to hide
that. ``filled`` is the same label map with thinner slices put between the measured ones
(``trasluz.prepare``). The display mesh is then built from it. Within the measured slices
the display mesh follows the scan; between them it is filled in, not measured. The
reference mesh, every measurement and gate 5 stay on the measured label map.

Filling cannot connect a narrow structure that lies elsewhere on the next slice: it
shrinks towards each slice and loses volume. A structure whose filled shape breaks a
volume limit of gate 5 is shown from its measured slices as they are, with their steps,
and its ``filled`` is False.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np
from scipy.ndimage import find_objects

from trasluz.core.structures import Structure, StructureTable
from trasluz.core.volume import Volume, load_nifti

from .decimate import SurfaceComplex
from .manifold import split_to_manifold
from .net import SurfaceNet, extract_net
from .smooth import DisplayParameters, smooth_net
from .surface import TriangleMesh, signed_volume_mm3
from .threads import in_threads
from .voxelise import SmallStructures, volume_limit


@dataclass(frozen=True)
class StructureMeshes:
    """Point n of one mesh is point n of the other, unless ``filled`` is set."""

    structure: Structure
    reference: TriangleMesh
    display: TriangleMesh
    touches_scan_edge: bool
    filled: bool = False
    """The display mesh was built with slices filled in between the measured ones."""
    moved_mm: np.ndarray | None = None
    """How far smoothing moved each display point, when the two meshes have different points.
    Not kept on disk."""

    def display_displacement_mm(self) -> np.ndarray:
        """How far smoothing moved each point."""
        if self.moved_mm is not None:
            return self.moved_mm
        if self.display.points.shape != self.reference.points.shape:
            raise ValueError("the reference and the display mesh have different points")
        return np.linalg.norm(self.display.points - self.reference.points, axis=1)


@dataclass(frozen=True)
class MeshSet:
    meshes: dict[str, StructureMeshes]
    display_parameters: DisplayParameters
    display_bound_mm: float
    empty_structures: list[str] = field(default_factory=list)
    shared: SurfaceComplex | None = None
    """All display surfaces as one object, for ``build_levels``. Not kept on disk.
    Structure numbers in it are positions in ``meshes``, starting at 1."""
    small: SmallStructures | None = None
    """Voxel masks that small structures are checked against. Not kept on disk."""
    effective_voxel_mm: float | None = None
    """Shortest side of a voxel of the scan, or of the model's grid where that is coarser."""


def build_meshes(
    labels: Volume,
    table: StructureTable,
    display: DisplayParameters | None = None,
    filled: Volume | None = None,
    outline: Volume | None = None,
) -> MeshSet:
    """Mesh every structure of ``table`` that has at least one voxel in ``labels``.

    The reference mesh is the exact outer boundary of the structure's voxels
    (vtkSurfaceNets3D without smoothing), placed with the volume's own affine. A
    structure cut off by the edge of the scan is closed at the outer face of its
    last voxels and marked with ``touches_scan_edge``. For ``filled`` see the module text.
    ``outline`` is on the grid of ``filled``, or of ``labels`` without it: how far each voxel
    centre is from the outline next to it, in mm. The display mesh then runs between the voxel
    centres instead of starting from the voxels' faces.
    """
    if outline is not None and not outline.same_grid(labels if filled is None else filled):
        raise ValueError("the distances to the outline are on another grid than the labels")
    if filled is None:
        return _build(labels, table, display, None, set(), outline)
    _check_filled(labels, filled)
    stepped: set[int] = set()
    while True:
        now = _with_steps(labels, filled, stepped)
        near = None if outline is None else _forget(outline, now, stepped)
        built = _build(labels, table, display, now, stepped, near)
        lost = _outside_volume_limits(built, labels) - stepped
        if not lost:
            return built
        stepped |= lost


def _with_steps(labels: Volume, filled: Volume, stepped: set[int]) -> Volume:
    """``filled``, with the labels in ``stepped`` replaced by their measured slices repeated."""
    if not stepped:
        return filled
    repeated = labels.data
    for axis, n in enumerate(np.array(filled.shape) // labels.shape):
        repeated = np.repeat(repeated, n, axis=axis)
    chosen = sorted(stepped)
    swap = np.isin(repeated, chosen) | np.isin(filled.data, chosen)
    return filled.with_data(np.where(swap, repeated, filled.data))


def _forget(outline: Volume, now: Volume, stepped: set[int]) -> Volume:
    """``outline`` without the labels in ``stepped``, whose voxels it was not made for."""
    if not stepped:
        return outline
    return outline.with_data(np.where(np.isin(now.data, sorted(stepped)), 0, outline.data))


def _outside_volume_limits(built: MeshSet, labels: Volume) -> set[int]:
    """Labels whose display mesh breaks a volume limit of gate 5."""
    boxes = find_objects(labels.data.astype(np.int32)) if labels.data.max() < 65536 else []

    def outside(item: StructureMeshes) -> bool:
        label = item.structure.label
        inside = labels.data[boxes[label - 1]] if boxes else labels.data
        limit = volume_limit(inside == label)
        measured = signed_volume_mm3(item.reference)
        return abs(signed_volume_mm3(item.display) / measured - 1) > limit

    items = list(built.meshes.values())
    bad = {m.structure.label for m, o in zip(items, in_threads(outside, items), strict=True) if o}
    shown = {n: m.display for n, m in enumerate(items, start=1)}
    return bad | {items[n - 1].structure.label for n in built.small.changed(shown)}


def _build(
    labels: Volume,
    table: StructureTable,
    display: DisplayParameters | None,
    filled: Volume | None,
    stepped: set[int],
    outline: Volume | None = None,
) -> MeshSet:
    display = display or DisplayParameters()
    compact, present = _compact_labels(labels.data, table)
    empty = [s.key for s in table.structures if s.label not in present]
    grid = labels if filled is None else filled
    bound = display.bound_mm(grid.affine, outline is not None)
    if not present:
        return MeshSet({}, display, bound, empty)

    measured, window = _crop_to_labels(labels.with_data(compact))
    volumes = np.bincount(measured.data.ravel(), minlength=len(present) + 1)
    volumes = volumes * measured.voxel_volume_mm3
    if filled is None:
        part = measured
    else:
        data, kept = _compact_labels(filled.data, table)
        if kept != present:
            raise ValueError("the filled label map does not hold the same structures")
        part, window = _crop_to_labels(filled.with_data(data))
    net = extract_net(part.data)
    exact = part.index_to_patient(net.corners)
    near = None if outline is None else outline.data[window]
    smooth = smooth_net(net, part.data, part.affine, display, volumes_mm3=volumes, outline=near)
    shared = _as_triangles(net, smooth, part.determinant < 0)
    groups = SideIndex(shared.sides, len(present))
    small = SmallStructures.of(labels.with_data(compact), find_objects(compact))
    shared = _ease_small_structures(shared, exact, groups, small)
    smooth = shared.points
    references = None if filled is None else _references(measured, len(present))

    def one(number: int) -> StructureMeshes:
        triangles, parents = structure_triangles(shared, groups, number)
        start, shown = (
            TriangleMesh(points[parents].mean(axis=1), triangles) for points in (exact, smooth)
        )
        structure = table.by_label(present[number - 1])
        if references is None:
            return StructureMeshes(structure, start, shown, _touches_edge(start, labels))
        reference = references[number - 1]
        moved = np.linalg.norm(shown.points - start.points, axis=1)
        edge = _touches_edge(reference, labels)
        is_filled = structure.label not in stepped
        return StructureMeshes(structure, reference, shown, edge, is_filled, moved)

    built = in_threads(one, range(1, len(present) + 1))
    voxel = np.maximum(labels.spacing, display.model_resolution_mm or 0.0).min()
    return MeshSet(
        {m.structure.key: m for m in built}, display, bound, empty, shared, small, float(voxel)
    )


def _references(measured: Volume, count: int) -> list[TriangleMesh]:
    net = extract_net(measured.data)
    exact = _as_triangles(net, measured.index_to_patient(net.corners), measured.determinant < 0)
    groups = SideIndex(exact.sides, count)

    def one(number: int) -> TriangleMesh:
        triangles, parents = structure_triangles(exact, groups, number)
        return TriangleMesh(exact.points[parents].mean(axis=1), triangles)

    return in_threads(one, range(1, count + 1))


def _check_filled(labels: Volume, filled: Volume) -> None:
    """Refuse a filled map that covers another box, or that changed a measured slice."""
    counts = np.array(filled.shape) / labels.shape
    n = np.rint(counts).astype(int)
    if np.any(counts != n) or np.any(n % 2 == 0):
        raise ValueError("each voxel of the scan must become an odd number of filled voxels")
    expected = labels.affine.copy()
    expected[:3, :3] /= n
    expected[:3, 3] = labels.index_to_patient(-(n // 2) / n)
    if not np.allclose(filled.affine, expected, atol=1e-3):
        raise ValueError("the filled label map does not cover the box of the measured one")
    middle = tuple(slice(k // 2, None, k) for k in n)
    if not np.array_equal(filled.data[middle], labels.data):
        raise ValueError("the filled label map changes a measured slice")


def _compact_labels(data: np.ndarray, table: StructureTable) -> tuple[np.ndarray, list[int]]:
    """Renumber labels 1..n. Refuses labels the table does not name."""
    if not np.issubdtype(data.dtype, np.integer) and data.dtype != bool:
        raise ValueError(f"a label map holds integers; got {data.dtype}")
    low, high = (int(data.min()), int(data.max())) if data.size else (0, 0)
    small = low >= 0 and high < 65536
    if small:  # counting is far cheaper than sorting a whole scan
        counts = sum(
            in_threads(lambda slab: np.bincount(slab.ravel(), minlength=high + 1), data)
        )
        values = np.flatnonzero(counts)
    else:
        values, inverse = np.unique(data, return_inverse=True)
    known = {s.label for s in table.structures}
    unknown = [int(v) for v in values if v != 0 and int(v) not in known]
    if unknown:
        raise ValueError(f"labels without an entry in the structure table: {unknown}")
    present = [int(v) for v in values if v != 0]
    number = {v: n for n, v in enumerate(present, start=1)}
    if small:
        lookup = np.zeros(high + 1, dtype=np.uint16)
        lookup[present] = np.arange(1, len(present) + 1)
        return lookup[data.astype(np.intp, copy=False) if data.dtype == bool else data], present
    lookup = np.array([number.get(int(v), 0) for v in values], dtype=np.uint16)
    return lookup[inverse].reshape(data.shape), present


def _crop_to_labels(labels: Volume) -> tuple[Volume, tuple[slice, ...]]:
    inside = labels.data != 0
    window = []
    for axis in range(3):
        used = np.flatnonzero(inside.any(axis=tuple(a for a in range(3) if a != axis)))
        window.append(slice(int(used[0]), int(used[-1]) + 1))
    affine = labels.affine.copy()
    affine[:3, 3] = labels.index_to_patient(np.array([w.start for w in window]))
    return Volume(data=labels.data[tuple(window)], affine=affine), tuple(window)


def _start_at_shorter_diagonal(quads: np.ndarray, points: np.ndarray) -> np.ndarray:
    """Rotate each quad so that the diagonal from its first corner is the shorter one."""
    p = points[quads]
    first = np.linalg.norm(p[:, 2] - p[:, 0], axis=1)
    second = np.linalg.norm(p[:, 3] - p[:, 1], axis=1)
    # The margin keeps the choice stable when both are equal up to rounding.
    return np.where((second < first * (1 - 1e-9))[:, None], np.roll(quads, -1, axis=1), quads)


def _as_triangles(net: SurfaceNet, points: np.ndarray, reverse: bool) -> SurfaceComplex:
    """Two triangles per voxel face, with normals from the first label to the second.

    ``reverse`` is set for a negative-determinant affine: taking index space to
    patient space then turns every winding around, and this turns it back.
    """
    quads = _start_at_shorter_diagonal(net.quads, points)
    if reverse:
        quads = quads[:, [0, 3, 2, 1]]
    return SurfaceComplex(
        points=points,
        triangles=np.concatenate([quads[:, [0, 1, 2]], quads[:, [0, 2, 3]]]),
        sides=np.concatenate([net.labels, net.labels]),
        voxels=np.concatenate([net.voxels, net.voxels]),
    )


class SideIndex:
    """Which triangles of a surface complex have a given structure on either side."""

    def __init__(self, sides: np.ndarray, count: int) -> None:
        self._order = [np.argsort(sides[:, s], kind="stable") for s in (0, 1)]
        self._start = [
            np.searchsorted(sides[order, s], np.arange(count + 2))
            for s, order in enumerate(self._order)
        ]

    def of(self, number: int) -> tuple[np.ndarray, np.ndarray]:
        first, second = (
            order[start[number] : start[number + 1]]
            for order, start in zip(self._order, self._start, strict=True)
        )
        return first, second


def _ease_small_structures(
    shared: SurfaceComplex, exact: np.ndarray, groups: SideIndex, small: SmallStructures
) -> SurfaceComplex:
    """Halve, and at last cancel, the smoothing of small structures that lose their voxels."""
    faces = {n: np.concatenate(groups.of(n)) for n in small.masks}
    for factor in (0.5, 0.5, 0.5, 0.0):
        meshes = {}
        for n in small.masks:
            first, second = groups.of(n)
            triangles = np.concatenate([shared.triangles[first], shared.triangles[second][:, ::-1]])
            used, triangles = np.unique(triangles, return_inverse=True)
            meshes[n] = TriangleMesh(shared.points[used], triangles.reshape(-1, 3))
        changed = small.changed(meshes)
        if not changed:
            break
        at = np.unique(shared.triangles[np.concatenate([faces[n] for n in changed])])
        points = shared.points.copy()
        points[at] = exact[at] + factor * (points[at] - exact[at])
        shared = replace(shared, points=points)
    return shared


def structure_triangles(
    shared: SurfaceComplex, groups: SideIndex, number: int
) -> tuple[np.ndarray, np.ndarray]:
    """Closed, outward-facing triangles of one structure, and the two shared points
    whose midpoint each of its points is (nearly always the same one twice)."""
    first, second = groups.of(number)
    faces = np.concatenate([shared.triangles[first], shared.triangles[second][:, ::-1]])
    owner = np.concatenate([shared.voxels[first, 0], shared.voxels[second, 1]])
    return split_to_manifold(faces, owner, len(shared.points))


def _touches_edge(reference: TriangleMesh, grid: Volume) -> bool:
    index = grid.patient_to_index(reference.points)
    last = np.array(grid.shape) - 0.5
    return bool(np.any(index < -0.5 + 1e-3) or np.any(index > last - 1e-3))


def mesh_files(
    labels_path: str | Path,
    table_path: str | Path,
    out_dir: str | Path,
    display: DisplayParameters | None = None,
):
    """The stage as a file-to-file step. Returns the manifest it wrote."""
    from .store import save_mesh_set

    meshes = build_meshes(load_nifti(labels_path), StructureTable.load(table_path), display)
    return save_mesh_set(meshes, out_dir, labels_path=labels_path)
