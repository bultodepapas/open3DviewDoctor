"""Extract polylines from the frozen surfaces on the true centre planes."""

import itertools
import sys
from pathlib import Path

import numpy as np
from stage6 import verified, verify_sidecar, write, write_sidecar
from surface import read
from vtkmodules.util.numpy_support import vtk_to_numpy
from vtkmodules.vtkCommonDataModel import vtkPlane
from vtkmodules.vtkFiltersCore import vtkCutter, vtkStripper

from trasluz.mesh import to_polydata


def intersect(poly, matrix):
    a = np.asarray(matrix)
    plane = vtkPlane()
    plane.SetOrigin(*a[:3, 3])
    axis = np.cross(a[:3, 0], a[:3, 1])
    plane.SetNormal(*(axis / np.linalg.norm(axis)))
    cut = vtkCutter()
    cut.SetCutFunction(plane)
    cut.SetInputData(poly)
    lines = vtkStripper()
    lines.JoinContiguousSegmentsOn()
    lines.SetInputConnection(cut.GetOutputPort())
    lines.Update()
    obj = lines.GetOutput()
    if not obj.GetNumberOfLines():
        return
    source = vtk_to_numpy(obj.GetPoints().GetData())
    offsets = vtk_to_numpy(obj.GetLines().GetOffsetsArray())
    indices = vtk_to_numpy(obj.GetLines().GetConnectivityArray())
    for start, stop in itertools.pairwise(offsets):
        path = source[indices[start:stop]]
        if len(path) > 1:
            yield path


def run(out):
    rows = verified(out / "planes.json")
    digest = verify_sidecar(out / "v5.npz")
    meshes = {k: to_polydata(m) for k, m in read(out / "v5.npz").items()}
    arrays = {}
    worst = 0.0
    for i, row in enumerate(rows, 1):
        a = np.asarray(row["matrix"])
        normal = a[:3, 2] / np.linalg.norm(a[:3, 2])
        for k, poly in meshes.items():
            for j, contour in enumerate(intersect(poly, a)):
                pts = contour.astype("f")
                worst = max(worst, float(abs((pts - a[:3, 3]) @ normal).max()))
                arrays[f"{i}__{k}__{j}"] = pts
    if not arrays or worst > 0.0002:
        raise ValueError("Unexpected out-of-plane section")
    path = out / "cuts.npz"
    np.savez_compressed(path, **arrays)
    write(
        out / "cuts.json",
        {
            "geometry": digest,
            "planes": verify_sidecar(out / "planes.json"),
            "contours": len(arrays),
            "points": sum(map(len, arrays.values())),
            "worst_plane_mm": worst,
            "archive": write_sidecar(path),
        },
    )


if __name__ == "__main__":
    run(Path(sys.argv[1]))
