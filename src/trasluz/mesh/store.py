"""Mesh sets on disk: one VTP file per mesh and a manifest with their hashes."""

from __future__ import annotations

import re
from pathlib import Path

import numpy as np
from pydantic import BaseModel, ConfigDict
from vtkmodules.util.numpy_support import numpy_to_vtk, vtk_to_numpy
from vtkmodules.vtkCommonCore import vtkPoints, vtkStringArray, vtkVersion
from vtkmodules.vtkCommonDataModel import vtkCellArray, vtkPolyData
from vtkmodules.vtkIOXML import vtkXMLPolyDataReader, vtkXMLPolyDataWriter

from trasluz.core.hashing import HashMismatch, sha256_file
from trasluz.core.structures import Structure

from .build import MeshSet, StructureMeshes
from .smooth import DisplayParameters
from .surface import MeshStats, TriangleMesh, mesh_stats

MANIFEST_NAME = "meshes.json"
_FRAME = "LPS mm"
_SAFE_KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.\-]*")


class MeshEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    structure: Structure
    reference_file: str
    reference_sha256: str
    reference: MeshStats
    display_file: str
    display_sha256: str
    display: MeshStats
    display_displacement_max_mm: float
    display_displacement_mean_mm: float
    touches_scan_edge: bool


class MeshManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = "0.1"
    frame: str = _FRAME
    labels_sha256: str | None = None
    vtk_version: str
    display_bound_mm: float
    display_parameters: dict[str, float | int | None]
    empty_structures: list[str]
    meshes: list[MeshEntry]


def to_polydata(mesh: TriangleMesh) -> vtkPolyData:
    """The mesh as a VTK object with float64 points."""
    points = vtkPoints()
    points.SetDataTypeToDouble()
    points.SetData(numpy_to_vtk(np.ascontiguousarray(mesh.points), deep=True))
    offsets = np.arange(0, 3 * len(mesh.triangles) + 1, 3, dtype=np.int64)
    cells = vtkCellArray()
    cells.SetData(
        numpy_to_vtk(offsets, deep=True),
        numpy_to_vtk(np.ascontiguousarray(mesh.triangles).ravel(), deep=True),
    )
    poly = vtkPolyData()
    poly.SetPoints(points)
    poly.SetPolys(cells)
    return poly


def write_vtp(mesh: TriangleMesh, path: str | Path) -> None:
    """Write points (float64, LPS mm) and triangles, with the frame named in the field data."""
    poly = to_polydata(mesh)
    frame = vtkStringArray()
    frame.SetName("frame")
    frame.InsertNextValue(_FRAME)
    poly.GetFieldData().AddArray(frame)
    writer = vtkXMLPolyDataWriter()
    writer.SetFileName(str(path))
    writer.SetInputData(poly)
    if writer.Write() != 1:
        raise OSError(f"VTK could not write {path}")


def read_vtp(path: str | Path) -> TriangleMesh:
    """Read a mesh written by :func:`write_vtp`. Refuses a file that names no LPS mm frame."""
    if not Path(path).is_file():
        raise FileNotFoundError(path)
    reader = vtkXMLPolyDataReader()
    reader.SetFileName(str(path))
    reader.Update()
    poly = reader.GetOutput()
    frame = poly.GetFieldData().GetAbstractArray("frame")
    if frame is None or frame.GetValue(0) != _FRAME:
        raise ValueError(f"{path}: the file does not say that its points are in {_FRAME}")
    if poly.GetNumberOfPolys() == 0:
        raise ValueError(f"{path}: the file holds no triangles")
    offsets = vtk_to_numpy(poly.GetPolys().GetOffsetsArray())
    if not np.all(np.diff(offsets) == 3):
        raise ValueError(f"{path}: not every face is a triangle")
    return TriangleMesh(
        points=vtk_to_numpy(poly.GetPoints().GetData()).astype(np.float64),
        triangles=vtk_to_numpy(poly.GetPolys().GetConnectivityArray()).reshape(-1, 3).copy(),
    )


def save_mesh_set(
    meshes: MeshSet, folder: str | Path, labels_path: str | Path | None = None
) -> MeshManifest:
    """Write ``reference/<key>.vtp``, ``display/<key>.vtp`` and ``meshes.json``."""
    folder = Path(folder)
    entries = []
    for key, item in meshes.meshes.items():
        if not _SAFE_KEY.fullmatch(key):
            raise ValueError(f"structure key {key!r} cannot be used as a file name")
        files, hashes = {}, {}
        for kind, mesh in (("reference", item.reference), ("display", item.display)):
            (folder / kind).mkdir(parents=True, exist_ok=True)
            files[kind] = f"{kind}/{key}.vtp"
            write_vtp(mesh, folder / files[kind])
            hashes[kind] = sha256_file(folder / files[kind])
        moved = item.display_displacement_mm()
        entries.append(
            MeshEntry(
                structure=item.structure,
                reference_file=files["reference"],
                reference_sha256=hashes["reference"],
                reference=mesh_stats(item.reference),
                display_file=files["display"],
                display_sha256=hashes["display"],
                display=mesh_stats(item.display),
                display_displacement_max_mm=float(moved.max()),
                display_displacement_mean_mm=float(moved.mean()),
                touches_scan_edge=item.touches_scan_edge,
            )
        )
    p = meshes.display_parameters
    manifest = MeshManifest(
        labels_sha256=sha256_file(labels_path) if labels_path else None,
        vtk_version=vtkVersion().GetVTKVersion(),
        display_bound_mm=meshes.display_bound_mm,
        display_parameters={
            "iterations": p.iterations,
            "relaxation": p.relaxation,
            "inflation": p.inflation,
            "max_displacement_mm": p.max_displacement_mm,
        },
        empty_structures=meshes.empty_structures,
        meshes=entries,
    )
    folder.mkdir(parents=True, exist_ok=True)
    text = manifest.model_dump_json(indent=2) + "\n"
    (folder / MANIFEST_NAME).write_text(text, encoding="utf-8")
    return manifest


def load_mesh_set(folder: str | Path) -> MeshSet:
    """Read a folder written by :func:`save_mesh_set`, checking every hash."""
    folder = Path(folder)
    text = (folder / MANIFEST_NAME).read_text(encoding="utf-8")
    manifest = MeshManifest.model_validate_json(text)
    if manifest.frame != _FRAME:
        raise ValueError(f"{folder}: unexpected frame {manifest.frame!r}")
    meshes = {}
    for e in manifest.meshes:
        for file, digest in (
            (e.reference_file, e.reference_sha256),
            (e.display_file, e.display_sha256),
        ):
            if sha256_file(folder / file) != digest:
                raise HashMismatch(f"{folder / file}: the content does not match the manifest")
        meshes[e.structure.key] = StructureMeshes(
            structure=e.structure,
            reference=read_vtp(folder / e.reference_file),
            display=read_vtp(folder / e.display_file),
            touches_scan_edge=e.touches_scan_edge,
        )
    p = manifest.display_parameters
    return MeshSet(
        meshes=meshes,
        display_parameters=DisplayParameters(
            iterations=int(p["iterations"]),
            relaxation=float(p["relaxation"]),
            inflation=float(p["inflation"]),
            max_displacement_mm=p["max_displacement_mm"],
        ),
        display_bound_mm=manifest.display_bound_mm,
        empty_structures=manifest.empty_structures,
    )
