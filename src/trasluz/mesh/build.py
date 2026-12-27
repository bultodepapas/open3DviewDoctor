"""Label map and structure table to one reference and one display mesh per structure."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from trasluz.core.structures import Structure, StructureTable
from trasluz.core.volume import Volume, load_nifti

from .manifold import split_to_manifold
from .net import SurfaceNet, extract_net
from .smooth import DisplayParameters, smooth_corners
from .surface import TriangleMesh


@dataclass(frozen=True)
class StructureMeshes:
    """Both meshes have the same triangles; point n of one is point n of the other."""

    structure: Structure
    reference: TriangleMesh
    display: TriangleMesh
    touches_scan_edge: bool

    def display_displacement_mm(self) -> np.ndarray:
        """How far smoothing moved each point."""
        return np.linalg.norm(self.display.points - self.reference.points, axis=1)


@dataclass(frozen=True)
class MeshSet:
    meshes: dict[str, StructureMeshes]
    display_parameters: DisplayParameters
    display_bound_mm: float
    empty_structures: list[str] = field(default_factory=list)


def build_meshes(
    labels: Volume, table: StructureTable, display: DisplayParameters | None = None
) -> MeshSet:
    """Mesh every structure of ``table`` that has at least one voxel in ``labels``.

    The reference mesh is the exact outer boundary of the structure's voxels
    (vtkSurfaceNets3D without smoothing), placed with the volume's own affine. A
    structure cut off by the edge of the scan is closed at the outer face of its
    last voxels and marked with ``touches_scan_edge``.
    """
    display = display or DisplayParameters()
    compact, present = _compact_labels(labels.data, table)
    empty = [s.key for s in table.structures if s.label not in present]
    bound = display.bound_mm(labels.affine)
    if not present:
        return MeshSet({}, display, bound, empty)

    net = extract_net(compact)
    exact = labels.index_to_patient(net.corners)
    smooth = smooth_corners(net.corners, net.quads, labels.affine, display)
    quads = _start_at_shorter_diagonal(net.quads, smooth)
    meshes = {}
    for number, label in enumerate(present, start=1):
        structure = table.by_label(label)
        triangles, parents = _structure_triangles(net, quads, number, labels.determinant < 0)
        reference, shown = (
            TriangleMesh(points[parents].mean(axis=1), triangles) for points in (exact, smooth)
        )
        edge = _touches_edge(reference, labels)
        meshes[structure.key] = StructureMeshes(structure, reference, shown, edge)
    return MeshSet(meshes, display, bound, empty)


def _compact_labels(data: np.ndarray, table: StructureTable) -> tuple[np.ndarray, list[int]]:
    """Renumber labels 1..n. Refuses labels the table does not name."""
    if not np.issubdtype(data.dtype, np.integer) and data.dtype != bool:
        raise ValueError(f"a label map holds integers; got {data.dtype}")
    values, inverse = np.unique(data, return_inverse=True)
    known = {s.label for s in table.structures}
    unknown = [int(v) for v in values if v != 0 and int(v) not in known]
    if unknown:
        raise ValueError(f"labels without an entry in the structure table: {unknown}")
    present = [int(v) for v in values if v != 0]
    lookup = np.array([0 if v == 0 else present.index(int(v)) + 1 for v in values], dtype=np.uint16)
    return lookup[inverse].reshape(data.shape), present


def _start_at_shorter_diagonal(quads: np.ndarray, points: np.ndarray) -> np.ndarray:
    """Rotate each quad so that the diagonal from its first corner is the shorter one."""
    p = points[quads]
    first = np.linalg.norm(p[:, 2] - p[:, 0], axis=1)
    second = np.linalg.norm(p[:, 3] - p[:, 1], axis=1)
    # The margin keeps the choice stable when both are equal up to rounding.
    return np.where((second < first * (1 - 1e-9))[:, None], np.roll(quads, -1, axis=1), quads)


def _structure_triangles(net: SurfaceNet, quads: np.ndarray, number: int, reverse: bool):
    """Closed, outward-facing triangles of one structure, and the net corners behind each point.

    ``reverse`` is set for a negative-determinant affine: taking index space to
    patient space then turns every winding around, and this turns it back.
    """
    first, second = (net.labels[:, side] == number for side in (0, 1))
    faces = np.concatenate([quads[first], quads[second][:, [0, 3, 2, 1]]])
    owner = np.concatenate([net.voxels[first, 0], net.voxels[second, 1]])
    if reverse:
        faces = faces[:, [0, 3, 2, 1]]
    triangles = np.concatenate([faces[:, [0, 1, 2]], faces[:, [0, 2, 3]]])
    return split_to_manifold(triangles, np.concatenate([owner, owner]), len(net.corners))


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
