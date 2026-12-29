"""Local, image-anchored candidate generation. No reflection or global relabelling."""

import json
import sys
from pathlib import Path

import numpy as np
from scipy import ndimage as ndi
from vtkmodules.util.numpy_support import numpy_to_vtk, vtk_to_numpy
from vtkmodules.vtkCommonDataModel import vtkImageData
from vtkmodules.vtkFiltersCore import vtkFlyingEdges3D

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "gold04"))
from refine04 import (
    TriangleMesh,
    document,
    load_views,
    local_views,
    mesh_stats,
    put,
    save,
    sealed,
    split,
    surfaces,
)
from release04 import verify

from trasluz.core.hashing import sha256_file
from trasluz.core.volume import load_nifti
from trasluz.mesh.distance import signed_distance_to_surface

LEVELS = (0.63, 0.5, 0.37)
STEP = 0.4
SERIES = ("cross", "source", "t1", "stir")


def locate(card, pixel):
    xy = np.asarray(pixel, float)
    if (
        not card["accepted"]
        or card["series"] != "cross"
        or xy.shape != (2,)
        or not np.isfinite(xy).all()
        or (xy < 0).any()
        or (xy >= card["size"]).any()
    ):
        raise ValueError("Expected a reviewed pixel on a registered coronal card")
    return (np.asarray(card["matrix"]) @ np.r_[xy, 0.0, 1.0])[:3]


def extract(field, origin, step, threshold, focus):
    """Keep the connected region containing the reviewed seed. Reject artificial box caps."""
    labels, _ = ndi.label(field > threshold)
    target = labels[tuple(np.rint((focus - origin) / step).astype(int))]
    if not target:
        raise ValueError("Unsupported seed")
    keep = labels == target
    if any(keep.take([0, -1], axis=i).any() for i in range(3)):
        raise ValueError("Numerical border crossed")
    data = np.where((labels != 0) & ~keep, 0.0, field)
    im = vtkImageData()
    im.SetDimensions(*field.shape)
    im.SetOrigin(*origin)
    im.SetSpacing(step, step, step)
    im.GetPointData().SetScalars(numpy_to_vtk(data.ravel(order="F"), deep=True))
    alg = vtkFlyingEdges3D()
    alg.SetInputData(im)
    alg.SetValue(0, threshold)
    alg.Update()
    out = alg.GetOutput()
    m = TriangleMesh(
        vtk_to_numpy(out.GetPoints().GetData()).copy(),
        vtk_to_numpy(out.GetPolys().GetConnectivityArray()).reshape(-1, 3).copy(),
    )
    stats = mesh_stats(m)
    if not stats.watertight or stats.signed_volume_mm3 <= 0 or len(split(m)) != 1:
        raise ValueError("Invalid proposal")
    return m


def lattice(mask, pose, focus, radii):
    radii = np.asarray(radii, float)
    if radii.shape != (3,) or not np.all((radii >= 5) & (radii <= 24)):
        raise ValueError("Bounded review only")
    n = np.ceil((radii + 2) / STEP).astype(int)
    delta = np.moveaxis(np.indices(2 * n + 1), 0, -1)
    delta = (delta - n) * STEP
    ijk = np.linalg.inv(mask.affine) @ pose
    coords = (delta + focus) @ ijk[:3, :3].T + ijk[:3, 3]
    prob = ndi.map_coordinates(
        np.asarray(mask.data, dtype=float),
        np.moveaxis(coords, -1, 0),
        order=1,
        mode="constant",
        cval=0.0,
    )
    envelope = np.linalg.norm(delta / radii, axis=-1)
    # Taper before reaching the edge. Never expand outside the review ellipsoid.
    field = ndi.gaussian_filter(prob, 0.68 / STEP) * np.clip((1 - envelope) * 4, 0.0, 1.0)
    return field, focus - n * STEP


def support(field, origin, im):
    """Discount a coronal prediction where the in-plane T2 signal lacks local contrast."""
    grid = np.moveaxis(np.indices(field.shape), 0, -1) * STEP + origin
    inv = np.linalg.inv(im.affine)
    coords = np.moveaxis(grid @ inv[:3, :3].T + inv[:3, 3], -1, 0)
    scale = float(np.percentile(im.data, 99))
    if scale <= 0:
        raise ValueError("No usable contrast")

    def blur(mm):
        sigma = [mm / d for d in im.spacing[:2]] + [0.0]
        return ndi.gaussian_filter(im.data.astype(float) / scale, sigma)

    # Only interpolate a soft weight between slices, never an additional observation.
    diff = ndi.map_coordinates(blur(5.0) - blur(0.9), coords, order=1, cval=-1.0)
    confidence = np.clip((diff + 0.05) / 0.14, 0.0, 1.0)
    return field * ndi.gaussian_filter(confidence, 0.6 / STEP)


def prepare(root, parent, volumes, base, request, out):
    rev = verify(root, parent)
    plan = document(request)
    if plan["scene"] != rev["files"]["gold04.blend"]:
        raise ValueError("Review of another scene")
    cards = document(parent / "guide.json")["cards"]
    card = next(c for c in cards if c["series"] == "cross" and c["slice"] == plan["slice"])
    focus = locate(card, plan["pixel"])
    views = load_views(root, volumes, SERIES)
    path = base / "registration.json"
    if sha256_file(path) != plan["registration"]:
        raise ValueError("Unexpected input record")
    reg = json.loads(path.read_bytes())
    table = reg["inputs"]
    if any(table[s + ".nii.gz"] != sealed(volumes / (s + ".nii.gz")) for s in ("source", "cross")):
        raise ValueError("Mixed studies")
    other = base / "other.nii.gz"
    matrix = views["cross"][1]
    if sha256_file(other) != table[other.name] or not np.allclose(
        reg["series"]["cross"]["matrix"], matrix, rtol=0, atol=1e-6
    ):
        raise ValueError("Different companion segmentation or pose")
    mask = load_nifti(other)
    field, origin = lattice(
        mask.with_data((mask.data == 50).astype("u1")), matrix, focus, plan["radii"]
    )
    if plan["gate"] == "sagittal":
        im, _ = next(local_views({"source": views["source"]}))
        field = support(field, origin, im)
    elif plan["gate"] != "none":
        raise ValueError("Unknown contrast weighting")
    proposals = {}
    old = surfaces(parent / "gold.npz")["sacrum"]
    if signed_distance_to_surface(focus[None], old)[0] <= 0:
        raise ValueError("Seed is already inside")
    for i, t in enumerate(LEVELS, 1):
        if field[tuple(np.rint((focus - origin) / STEP).astype(int))] <= t:
            continue
        candidate = extract(field, origin, STEP, t, focus)
        distances = signed_distance_to_surface(candidate.points, old)
        print(i, len(candidate.points), "overlap", (distances < -0.25).sum(), flush=True)
        if distances.min() < -0.25 and distances.max() > 0.5:
            proposals[f"patch{i}"] = candidate
    if not proposals:
        raise ValueError("No supported attached candidate")
    put(
        out / "inputs.json",
        {
            "parent": sealed(parent / "release04.json"),
            "request": plan,
            "focus": focus.tolist(),
            "levels": LEVELS,
            "step": STEP,
            "registration": plan["registration"],
            "companion": table[other.name],
            "volumes": {s: sealed(volumes / (s + ".nii.gz")) for s in SERIES},
            "staged": save(out / "proposal.npz", dict(base=old, **proposals)),
        },
    )


if __name__ == "__main__":
    prepare(*map(Path, sys.argv[1:]))
