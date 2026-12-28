"""Build a local occupancy grid from a sealed GOLD comparison. No intensity segmentation."""

import sys
from pathlib import Path

import numpy as np
from scipy import ndimage as ndi

LAB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LAB / "gold"))
from reference import BONES, DISCS, document, load_views, put, sealed, surfaces
from rescan import SERIES
from seal_gold import check

# isort: split
from canonical import copy_checked
from v4.forward import project

from trasluz.core.hashing import write_sidecar
from trasluz.core.volume import Volume

PITCH = 0.5


def stage(src, out, volumes):
    info = check(src)
    if info["edition"] != "GOLD 03" or src.resolve() == out.resolve() or out.is_symlink():
        raise ValueError("Expected a sealed parent and a separate private workspace")
    out.mkdir(exist_ok=True, mode=0o700)
    load_views(src, volumes, SERIES)
    base = {
        f: copy_checked(src / f, out / f)
        for f in (
            "gold.blend",
            "gold.npz",
            "guide.json",
            "gold.json",
            "marks.json",
            "registration.json",
            "release.json",
        )
    }
    meshes = surfaces(out / "gold.npz")
    p = np.vstack([meshes[k].points for k in (*BONES, *DISCS, "spinal_canal")])
    affine = np.diag([PITCH, PITCH, PITCH, 1.0])
    affine[:3, 3] = np.floor(p.min(0)) - 8
    shape = np.ceil((p.max(0) + 8 - affine[:3, 3]) / PITCH).astype(int) + 1
    image = Volume(np.broadcast_to(np.uint8(0), shape), affine)
    labels = np.zeros(shape, "u1")
    names = (*BONES, *DISCS)
    for i, k in enumerate(names):
        mask = project(meshes[k], image, np.eye(4), 0, sigma_mm=0) > 0.5
        labels[mask] = i + 1
    canal = project(meshes["spinal_canal"], image, np.eye(4), 0, sigma_mm=0) > 0.5
    cord = project(meshes["spinal_cord"], image, np.eye(4), 0, sigma_mm=0) > 0.5
    dist = ndi.distance_transform_edt((labels == 0) & ~cord).astype("f") * PITCH
    inside = ndi.distance_transform_edt(canal).astype("f") * PITCH
    path = out / "grid.npz"
    with path.open("xb") as f:
        np.savez_compressed(f, affine=affine, labels=labels, dist=dist, inside=inside)
    put(out / "basis.json", {"files": base, "grid": write_sidecar(path), "names": list(names)})


def axes(mesh):
    p = mesh.points
    z = np.linalg.eigh(np.cov(p.T))[1][:, 0]
    if z[2] < 0:
        z = -z
    y = np.cross(z, [1, 0, 0])
    y /= np.linalg.norm(y)
    basis = np.array([np.cross(y, z), y, z])
    return p.mean(0), basis


class Grid:
    def __init__(self, out):
        basis = document(out / "basis.json")
        if basis["grid"] != sealed(out / "grid.npz") or any(
            sealed(out / n) != h for n, h in basis["files"].items()
        ):
            raise ValueError("Mismatched scene")
        with np.load(out / "grid.npz") as z:
            self.affine = z["affine"]
            self.fields = {k: z[k] for k in ("labels", "dist", "inside")}
        self.meshes = surfaces(out / "gold.npz")

    def sample(self, k, p):
        return ndi.map_coordinates(
            self.fields[k],
            np.moveaxis((p - self.affine[:3, 3]) / PITCH, -1, 0),
            order=0 if k == "labels" else 1,
            mode="constant",
            cval=0,
        )

    def centre(self, z):
        # Smoothed centre of the existing canal on transverse grid sections.
        inside = self.fields["inside"]
        if not hasattr(self, "line"):
            a = self.affine
            weight = inside**2
            norm = weight.sum((0, 1))
            ok = norm > 1
            coords = []
            for i in (0, 1):
                v = np.arange(weight.shape[i]) * PITCH + a[i, 3]
                coords.append(ndi.gaussian_filter1d(((v @ weight.sum(1 - i))[ok] / norm[ok]), 4))
            self.line = (np.flatnonzero(ok) * PITCH + a[2, 3], coords)
        return np.stack([*(np.interp(z, self.line[0], c) for c in self.line[1]), z], axis=-1)


if __name__ == "__main__":
    stage(*map(Path, sys.argv[1:]))
