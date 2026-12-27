"""Private Blender image cards. Keep all rendered medical pixels inside the derived run."""

import json
import re
import sys
from pathlib import Path

import numpy as np
from review.pack import encode_image
from round3_fit import dump, input_view

from trasluz.core.hashing import write_sidecar


def corners(image, matrix, k):
    w, h = image.shape[:2]
    xyz = np.array([[-0.5, -0.5, k], [w - 0.5, -0.5, k], [w - 0.5, h - 0.5, k], [-0.5, h - 0.5, k]])
    p = image.index_to_patient(xyz)
    return (p - matrix[:3, 3]) @ matrix[:3, :3]


def prepare(base, out):
    reg = json.loads((base / "registration.json").read_text())
    names = {"source": "Sagital T2", "cross": "Coronal T2", "stir": "Sagital STIR"}
    names.update({k: "Axial T2 · " + k[2:] for k in reg["series"] if re.fullmatch("ax[0-9]+", k)})
    items = []
    for name, title in names.items():
        if name != "source" and not reg["series"][name]["accepted"]:
            continue
        image, matrix = input_view(base, reg, name)
        if (
            not np.allclose(matrix[:3, :3].T @ matrix[:3, :3], np.eye(3), atol=1e-6)
            or np.linalg.det(matrix[:3, :3]) < 0
        ):
            raise ValueError("Rigid transform required")
        low, high = np.percentile(image.data, [0.05, 99.98])
        if not np.isfinite(image.data).all() or high <= low:
            raise ValueError("Invalid intensities")
        for k in range(image.shape[2]):
            pts = corners(image, matrix, k)
            # Pixel centres must project exactly back to (0,0) and the diagonally opposite pixel.
            u = (pts[1] - pts[0]) / image.shape[0]
            v = (pts[3] - pts[0]) / image.shape[1]
            test = np.stack([pts[0] + 0.5 * (u + v), pts[2] - 0.5 * (u + v)])
            back = image.patient_to_index(test @ matrix[:3, :3].T + matrix[:3, 3])
            np.testing.assert_allclose(
                back, [[0, 0, k], [image.shape[0] - 1, image.shape[1] - 1, k]], atol=1e-4
            )
            items.append(
                {
                    "series": title,
                    "number": k + 1,
                    "size": image.shape[:2],
                    "corners_mm": pts.tolist(),
                    "png": encode_image(image.data[:, :, k], low, high),
                }
            )
    dump(out / "planes.json", items)
    write_sidecar(out / "planes.json")
    print("Planes", len(items))


if __name__ == "__main__":
    prepare(*map(Path, sys.argv[1:]))
