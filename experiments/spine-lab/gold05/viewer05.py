"""Package a switchable, full-resolution posterior comparison with the acquired images."""

import sys
from pathlib import Path

import numpy as np
from local05 import document, sealed, surfaces, verify

# isort: split

import viewer04


def pack(root, parent, neural, out):
    release = verify(root, parent)
    planes = document(out / "planes.json")
    cfg = document(out / "inputs.json")
    if (
        sealed(out / "parent.npz") != release["files"]["gold.npz"]
        or planes["baseline"] != release["files"]["gold.npz"]
        or cfg["parent"] != sealed(parent / "release04.json")
        or planes["comparison"] != release["files"]["planes.json"]
    ):
        raise ValueError("Wrong predecessor")

    def extend(data, geo, limits):
        old = surfaces(out / "parent.npz")["sacrum"]

        def xyz(points):
            return np.ascontiguousarray(points, dtype="f8").view("V24").ravel()

        diff = ~np.isin(xyz(geo["sacrum"].points), xyz(old.points))
        data["ref"]["sacrum"]["proposal"] = np.flatnonzero(diff).tolist()
        data["ref"]["earlier"] = {
            "n": len(old.points),
            "f": len(old.triangles),
            "limit": np.flatnonzero(limits.mask("sacrum", old.points)).tolist(),
            "buf": viewer04.compressed(
                old.points.astype("<f4").tobytes() + old.triangles.astype("<u4").tobytes()
            ),
        }
        data["posterior"] = {"focus": cfg["focus"], "slice": cfg["request"]["slice"]}

    viewer04.pack(root, out, neural, "gold05.blend", extend)


def customize(template):
    return (
        template.replace("GOLD 04", "GOLD 05")
        .replace("GOLD 03", "GOLD 04")
        .replace("gold04.blend", "gold05.blend")
        .replace("gold-03-neural", "gold-04")
        .replace("Revisión lumbar", "Sacro · revisión posterior")
        .replace(
            "Compara las superficies con la RM. Pulsa un punto de la imagen para localizarlo en 3D.",
            "El ocre señala la propuesta local. Alterna entre versiones o pulsa un punto de la RM para localizarlo en 3D.",
        )
        .replace(
            "recupera el contorno previo de L5–S1 en rosa.",
            "cambia el sacro en 3D y añade el contorno previo en rosa sobre la RM. La unión central sigue sin resolverse.",
        )
        .replace(
            "y en 2 también la referencia previa",
            "y en 2 el sacro previo en lugar de los contornos óseos actuales",
        )
        .replace(
            "<!-- PREVIEWS -->",
            '<nav aria-label="Renders"><strong>Blender</strong> <a href="posterior.png">GOLD 05</a> <a href="previous.png">GOLD 04</a> <a href="section.png">Corte actual</a> <a href="baseline.png">Corte previo</a></nav>',
        )
    )


if __name__ == "__main__":
    if sys.argv[1] == "pack":
        pack(*map(Path, sys.argv[2:]))
    elif sys.argv[1] == "render":
        viewer04.render(Path(sys.argv[2]), customize)
    else:
        raise ValueError("Use pack or render")
