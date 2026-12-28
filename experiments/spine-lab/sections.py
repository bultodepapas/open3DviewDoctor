"""Private slice comparisons using exact plane cuts through each indexed surface."""

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.collections import LineCollection
from surface import read, transform

from trasluz.core.volume import load_nifti


def cut(mesh, image, matrix, plane):
    xyz = image.patient_to_index(transform(matrix, mesh.points))
    z = xyz[:, 2] - plane
    tri = mesh.triangles
    # Each crossing has one edge from positive to nonpositive and one in reverse.
    which = z[tri] > 0
    active = np.any(which, axis=1) & ~np.all(which, axis=1)
    tri = tri[active]
    flags = which[active]
    pts = []
    for sign in (False, True):
        i, j = np.nonzero((flags == sign) & (np.roll(flags, -1, axis=1) != sign))
        a, b = tri[i, j], tri[i, (j + 1) % 3]
        along = z[a] / (z[a] - z[b])
        pts.append(xyz[a, :2] + along[:, None] * (xyz[b, :2] - xyz[a, :2]))
    return np.stack(pts, axis=1)


def sheet(base, out):
    reg = json.loads((base / "registration.json").read_text())["series"]
    cases = [("source", "Sagital T2"), ("cross", "Coronal T2"), ("stir", "Sagital STIR")]
    cases.extend(
        (key, "Axial T2 · " + key[2:])
        for key in reg
        if key.startswith("ax") and reg[key]["accepted"]
    )
    meshes = [read(out / (tag + ".npz")) for tag in ["reference", "final"]]
    dark = "#1d2328"
    for i in range(0, len(cases), 3):
        batch = cases[i : i + 3]
        fig, axes = plt.subplots(
            len(batch), 3, figsize=(12, 4.25 * len(batch)), squeeze=False, facecolor=dark
        )
        for col, title in enumerate(["Imagen", "Referencia", "Experimental"]):
            axes[0, col].set_title(title, color="white", fontsize=14, pad=11)
        for row, (key, title) in enumerate(batch):
            image = load_nifti(base / (key + ".nii.gz"))
            mat = np.eye(4) if key == "source" else np.array(reg[key]["matrix"])
            plane = image.shape[2] // 2
            if key == "cross":
                # Pick the acquired slice closest to the centroid of disc vertices.
                discs = np.concatenate(
                    [m.points for name, m in meshes[0].items() if name.startswith("intervertebral")]
                )
                plane = int(np.rint(np.median(image.patient_to_index(transform(mat, discs))[:, 2])))
            data = image.data[:, :, plane].T
            top = np.percentile(data, 99.7)
            for j, ax in enumerate(axes[row]):
                ax.imshow(data, cmap="gray", vmin=0, vmax=top, interpolation="bilinear")
                if j:
                    for m in meshes[j - 1].values():
                        lines = cut(m, image, mat, plane)
                        ax.add_collection(
                            LineCollection(
                                lines,
                                linewidths=0.68,
                                colors="#ffcf81" if j == 1 else "#56e8df",
                                alpha=0.94,
                            )
                        )
                w = image.shape[0]
                ax.set_xlim(0.12 * w, 0.88 * w)
                ax.set_ylim(0.88 * w, 0.12 * w)
                ax.axis("off")
                if j == 0:
                    ax.text(
                        0.02,
                        0.025,
                        title + "  ·  " + str(plane + 1) + "/" + str(image.shape[2]),
                        transform=ax.transAxes,
                        color="white",
                        fontsize=10,
                        bbox={"facecolor": dark, "edgecolor": "none", "alpha": 0.86},
                    )
        fig.subplots_adjust(
            left=0.012, right=0.988, wspace=0.026, hspace=0.02, bottom=0.045, top=0.95
        )
        fig.text(
            0.5,
            0.016,
            "Contornos estimados sobre cortes originales   ·   Uso educativo   ·   Los registros pueden tener error",
            ha="center",
            color="#dae3ea",
            fontsize=11,
        )
        fig.savefig(out / f"cortes-{i // 3 + 1}.png", dpi=165)
        plt.close(fig)


if __name__ == "__main__":
    sheet(*map(Path, sys.argv[1:]))
