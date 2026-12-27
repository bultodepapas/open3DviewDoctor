"""Bundle an offline anatomical comparison. Only recognised vertex and face arrays leave NPZ."""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from pathlib import Path

import numpy as np

from trasluz.core.hashing import sidecar_path, verify_sidecar, write_sidecar

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from viewer.pack import DESIGN, KEY, THREE, compressed

# The MuscleMap label convention in soft.NAMES supplies laterality.
MUSCLES = {
    5100: "Multífido toracolumbar",
    5110: "Erector de la columna",
    5120: "Psoas mayor",
    5130: "Cuadrado lumbar",
}
VESSELS = {"aorta": ("Aorta", "artery"), "inferior_vena_cava": ("Vena cava inferior", "vein")}
FRAGMENT = re.compile(r"ax[0-9]+_(51[0-3][12])")


def identify(key: str):
    """Return one control per anatomical name while preserving each fragment's geometry."""
    if re.fullmatch(r"(iliopsoas|autochthon)_(left|right)", key):
        label = "Iliopsoas" if key.startswith("ilio") else "Paravertebral"
        side = "izquierdo" if key.endswith("left") else "derecho"
        return key, label + " " + side, "muscle"
    match = FRAGMENT.fullmatch(key)
    if match:
        label = int(match[1])
        side = "izquierdo" if label % 10 == 1 else "derecho"
        return f"muscle_{label}", MUSCLES[label // 10 * 10] + " " + side, "muscle"
    if key in VESSELS:
        return key, *VESSELS[key]
    if not KEY.fullmatch(key):
        raise ValueError("Unrecognised anatomical structure")
    if key.startswith("vertebrae_"):
        return key, key.split("_")[1], "bone"
    if key.startswith("intervertebral_disc_"):
        return key, "–".join(key.split("_")[-2:]), "cartilage"
    if key == "sacrum":
        return key, "Sacro", "bone"
    return key, {"spinal_canal": "Canal vertebral", "spinal_cord": "Médula espinal"}[key], "nervous"


def model(path: Path):
    if sidecar_path(path).exists():
        verify_sidecar(path)
    parts = {}
    with np.load(path, allow_pickle=False) as arrays:
        vertices = {k[:-3] for k in arrays.files if k.endswith("__v")}
        faces = {k[:-3] for k in arrays.files if k.endswith("__f")}
        if vertices != faces or not vertices:
            raise ValueError("Expected matching vertices and faces")
        for key in sorted(vertices):
            group, label, tissue = identify(key)
            v = arrays[key + "__v"].astype("<f4")
            f = arrays[key + "__f"]
            if v.ndim != 2 or v.shape[1] != 3 or not len(v) or not np.isfinite(v).all():
                raise ValueError("Invalid LPS coordinates")
            if (
                f.ndim != 2
                or f.shape[1] != 3
                or not len(f)
                or f.dtype.kind not in "iu"
                or f.min() < 0
                or f.max() >= len(v)
            ):
                raise ValueError("Invalid triangle indices")
            # Same lossless byte grouping as viewer.pack. Keep disjoint pieces separate.
            raw = v.T.copy().view("u1").reshape(-1, 4).T.tobytes()
            raw += np.diff(f.astype("<i4").ravel(), prepend=np.int32(0)).astype("<i4").tobytes()
            item = parts.setdefault(group, {"label": label, "tissue": tissue, "pieces": []})
            item["pieces"].append({"n": len(v), "m": len(f), "buffer": compressed(raw)})
    return parts


def pack(out: Path):
    modules = [
        compressed((THREE / name).read_bytes())
        for name in ("three.core.js", "three.module.js", "addons/controls/OrbitControls.js")
    ]
    html = (HERE / "anatomy.html").read_text()
    html = html.replace("/*TOKENS*/", (DESIGN / "tokens.css").read_text())
    html = html.replace("<!--ICONS-->", (DESIGN / "icons.svg").read_text())
    html = html.replace("<!--LICENSE-->", "<!--\n" + (THREE / "LICENSE").read_text() + "\n-->")
    html = html.replace("/*MODULES*/", json.dumps(modules))
    html = html.replace("/*VIEWER*/", (HERE / "anatomy.js").read_text())
    models = [model(out / filename) for filename in ("previous.npz", "combined.npz")]
    if "autochthon_left" in models[1] or "iliopsoas_left" in models[1]:
        html = html.replace(
            "Los músculos son fragmentos de consenso entre dos series axiales. Se conservan los huecos entre grupos de cortes.",
            "Estimación sagital parcial. Los límites del campo recortan ambos lados de estos grupos musculares.",
        )
        html = html.replace(" fragmento axial", " grupo parcial").replace(
            " fragmentos axiales", " grupos parciales"
        )
        html = html.replace("Versión 4", "V4 · Grupos sagitales")
    payload = json.dumps(models, separators=(",", ":")).replace("<", r"\u003c")
    output = out / "anatomia.html"
    with tempfile.NamedTemporaryFile("w", dir=out, encoding="utf-8", delete=False) as f:
        f.write(html.replace("<!--MODELS-->", payload))
    Path(f.name).replace(output)
    write_sidecar(output)
    print(
        "Anatomy viewer",
        len(models[1]),
        "structures",
        sum(len(m["pieces"]) for m in models[1].values()),
        "meshes",
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    pack(p.parse_args().out)
