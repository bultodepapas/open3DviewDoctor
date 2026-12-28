"""Geometry-only gradient for explanatory sagittal caps in Blender."""

import sys
from pathlib import Path

import numpy as np
from rim_pairs import lattice
from scipy import ndimage as nd

# isort: split
from reference import DISCS, document, sealed, surfaces

from trasluz.core.hashing import write_sidecar


def slice_field(mesh):
    mat, (cover, core) = lattice(mesh, "disc")
    # Slice through this disc's centre in patient coordinates. No MR intensities.
    centre = mesh.points[:, 0].mean()
    index = (centre - mat[0, 3]) / mat[0, 0]
    i = int(index)
    f = index - i

    def plane(field):
        return field[i] * (1 - f) + field[i + 1] * f

    w = plane(cover)
    result = nd.gaussian_filter(plane(core), 0.72) / np.maximum(nd.gaussian_filter(w, 0.72), 0.04)
    # Blender rows run along +Z. The UV origin is the lower edge of the first texel.
    return np.r_[centre, mat[1:3, 3] - mat[0, 0] * 0.5, mat[0, 0]], result.T.clip(0, 1).astype("f")


def sections(out):
    path = out / "gold.npz"
    if sealed(path) != document(out / "choice.json")["assembly"]:
        raise ValueError("Geometry changed")
    parts = surfaces(path)
    data = {"assembly": np.array(sealed(path))}
    for k in DISCS:
        data[k + "_plane"], data[k] = slice_field(parts[k])
    dest = out / "sections.npz"
    with dest.open("xb") as f:
        np.savez_compressed(f, **data)
    write_sidecar(dest)


if __name__ == "__main__":
    sections(Path(sys.argv[1]))
