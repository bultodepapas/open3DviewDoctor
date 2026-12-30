"""An isosurface of the fused volume with a positional deviation at every vertex.

No learned segmentation is involved. The surface is the level set of the
estimated intensity. To first order a level set moves by the intensity error
divided by the gradient magnitude, so the positional deviation in millimetres
is `sd / |gradient|`. It is large where no plane looks or where the boundary is
faint. The surface is a picture of bright signal. It names no tissue.
"""

import argparse
from pathlib import Path

import numpy as np
from scipy.ndimage import map_coordinates


def level_set(volume, level, min_faces=3000):
    """Triangles of one level in lattice index coordinates, small pieces removed."""
    import vtk
    from vtk.util import numpy_support as ns

    # A dark border closes the surface where it would leave the lattice.
    volume = np.pad(volume, 1)
    image = vtk.vtkImageData()
    image.SetDimensions(*volume.shape)
    image.GetPointData().SetScalars(ns.numpy_to_vtk(volume.ravel(order="F"), deep=True))
    edges = vtk.vtkFlyingEdges3D()
    edges.SetInputData(image)
    edges.SetValue(0, level)
    edges.ComputeNormalsOff()
    regions = vtk.vtkPolyDataConnectivityFilter()
    regions.SetInputConnection(edges.GetOutputPort())
    regions.SetExtractionModeToAllRegions()
    regions.ColorRegionsOn()
    regions.Update()
    poly = regions.GetOutput()
    points = ns.vtk_to_numpy(poly.GetPoints().GetData()).astype(float)
    faces = ns.vtk_to_numpy(poly.GetPolys().GetConnectivityArray()).reshape(-1, 3)
    region = ns.vtk_to_numpy(poly.GetPointData().GetScalars()).astype(int)
    size = np.bincount(region[faces[:, 0]])
    keep = size[region[faces[:, 0]]] >= min_faces
    faces = faces[keep]
    used = np.unique(faces)
    remap = np.full(len(points), -1)
    remap[used] = np.arange(len(used))
    return points[used] - 1, remap[faces]


def positional_sd(volume, sd, spacing, index, floor=1e-4):
    """First-order deviation of the level set along its normal, in mm."""
    grads = np.gradient(volume.astype(float), *spacing)
    norm = np.sqrt(sum(g * g for g in grads))
    at = lambda field: map_coordinates(field, index.T, order=1, mode="nearest")
    return at(sd.astype(float)) / np.maximum(at(norm), floor)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("build")
    p.add_argument("--level", type=float, default=0.55)
    args = p.parse_args()
    root = Path(args.build)
    volume, sd, affine = (np.load(root / f"{k}.npy") for k in ("volume", "sd", "affine"))
    spacing = np.linalg.norm(affine[:3, :3], axis=0)
    index, faces = level_set(volume, args.level)
    if np.linalg.det(affine[:3, :3]) < 0:
        faces = faces[:, ::-1]
    world = index @ affine[:3, :3].T + affine[:3, 3]
    spread = positional_sd(volume, sd, spacing, index)
    seen = map_coordinates(
        np.load(root / "support.npy").astype(float), index.T, order=0, mode="nearest"
    )
    np.savez_compressed(
        root / "surface.npz",
        points=world.astype("f"),
        faces=faces.astype(np.int32),
        sd_mm=spread.astype("f"),
        support=seen.astype(np.uint8),
        level=args.level,
    )
    print(
        len(world),
        "vertices",
        len(faces),
        "faces",
        "median sd mm",
        float(np.median(spread)),
        "90th",
        float(np.quantile(spread, 0.9)),
    )


if __name__ == "__main__":
    main()
