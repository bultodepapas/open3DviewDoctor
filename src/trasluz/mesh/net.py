"""Surface extraction with vtkSurfaceNets3D, in voxel-index space.

Measured behaviour of the unsmoothed filter in VTK 9.7.3: every output point is
a corner shared by eight voxels (index + 0.5 on each axis), every quad is one
voxel face between two labels, ``BoundaryLabels`` holds the label on each side
and the quad's normal points from the first label to the second. The surface is
left open where a label touches the edge of the array, hence the one-voxel
border added here. Those facts are re-checked on every call, because the whole
stage rests on them.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from vtkmodules.util.numpy_support import numpy_to_vtk, vtk_to_numpy
from vtkmodules.vtkCommonDataModel import vtkImageData
from vtkmodules.vtkFiltersCore import vtkSurfaceNets3D


class SurfaceNetError(RuntimeError):
    """VTK returned a surface that does not match the label map."""


@dataclass(frozen=True)
class SurfaceNet:
    """All label boundaries of one label map, sharing corners between neighbours.

    ``corners`` (n, 3): voxel-corner positions in index units, always k + 0.5.
    ``quads`` (m, 4): corners of each voxel face; the normal in index space
    points from ``inside`` to ``outside``.
    ``labels`` (m, 2): the label on the inside and on the outside.
    ``voxels`` (m, 2): flat ids of the two voxels, unique within the label map.
    """

    corners: np.ndarray
    quads: np.ndarray
    labels: np.ndarray
    voxels: np.ndarray


def extract_net(labels: np.ndarray) -> SurfaceNet:
    """Boundaries of every non-zero label. ``labels`` holds small non-negative integers."""
    padded = np.pad(np.asarray(labels, dtype=np.uint16), 1)
    present = np.flatnonzero(np.bincount(padded.ravel()))
    present = present[present > 0]
    if not len(present):
        raise ValueError("the label map holds no labelled voxel")

    image = vtkImageData()
    image.SetDimensions(padded.shape)
    flat = padded.ravel(order="F")  # VTK stores x fastest
    image.GetPointData().SetScalars(numpy_to_vtk(flat, deep=False))
    nets = vtkSurfaceNets3D()
    nets.SetInputData(image)
    nets.SetNumberOfLabels(len(present))
    for n, value in enumerate(present):
        nets.SetLabel(n, float(value))
    nets.SetBackgroundLabel(0.0)
    nets.SmoothingOff()
    nets.SetOutputMeshTypeToQuads()
    nets.Update()
    out = nets.GetOutput()

    points = vtk_to_numpy(out.GetPoints().GetData()).astype(np.float64)
    quads = vtk_to_numpy(out.GetPolys().GetConnectivityArray()).astype(np.int64).reshape(-1, 4)
    sides = vtk_to_numpy(out.GetCellData().GetArray("BoundaryLabels")).astype(np.int64)
    if out.GetNumberOfPolys() != len(quads) or not np.all(points % 1.0 == 0.5):
        raise SurfaceNetError("unexpected output of vtkSurfaceNets3D: not one quad per voxel face")

    # VTK repeats a corner where several sheets meet; one id per corner is needed here.
    cells = np.floor(points).astype(np.int64)
    _, first, inverse = np.unique(
        np.ravel_multi_index(cells.T, padded.shape), return_index=True, return_inverse=True
    )
    quads = inverse[quads]
    points = points[first]
    voxels = _face_voxels(points, quads, sides, padded)
    return SurfaceNet(corners=points - 1.0, quads=quads, labels=sides, voxels=voxels)


def _face_voxels(points, quads, sides, padded) -> np.ndarray:
    """The two voxels each quad separates, inside first. Checks VTK's labels and winding."""
    p = points[quads]
    normal = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    if not np.all(np.abs(normal).sum(axis=1) == 1.0):
        raise SurfaceNetError("a quad of vtkSurfaceNets3D is not a unit voxel face")
    centre = p.mean(axis=1)
    inside = np.rint(centre - normal / 2).astype(np.int64)
    outside = np.rint(centre + normal / 2).astype(np.int64)
    found = np.stack([padded[tuple(inside.T)], padded[tuple(outside.T)]], axis=1)
    if not np.array_equal(found, sides):
        raise SurfaceNetError("vtkSurfaceNets3D boundary labels disagree with the label map")
    return np.stack(
        [np.ravel_multi_index(v.T, padded.shape) for v in (inside, outside)], axis=1
    )
