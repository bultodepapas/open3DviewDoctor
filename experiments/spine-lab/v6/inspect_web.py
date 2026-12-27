"""Build a standalone read-only inspection page from checked arrays."""

import argparse
import json
import sys
import tempfile
from pathlib import Path

import numpy as np

from trasluz.core.hashing import verify_sidecar, write_sidecar

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from viewer.pack import KEY, THREE, compressed


def label(key):
    if not KEY.fullmatch(key):
        raise ValueError("Unexpected mesh label")
    if key.startswith("intervertebral_disc_"):
        return "Disc " + "–".join(key.split("_")[-2:])
    if key.startswith("vertebrae_"):
        return "Vertebra " + key.split("_")[-1]
    return key.replace("_", " ").capitalize()


def inputs(out):
    hashes = {n: verify_sidecar(out / (n + ".npz")) for n in ("v5", "distances", "support")}
    for tag in ("support", "distances"):
        path = out / (tag + ".json")
        if path.exists():
            verify_sidecar(path)
            report = json.loads(path.read_text())
            model, field = (
                (report["model_sha256"], report["support_sha256"])
                if tag == "support"
                else (report["inputs"]["new"], report["field_sha256"])
            )
            if model != hashes["v5"] or field != hashes[tag]:
                raise ValueError("Field belongs to a different model or report")
    parts = []
    with (
        np.load(out / "v5.npz", allow_pickle=False) as meshes,
        np.load(out / "distances.npz", allow_pickle=False) as distances,
        np.load(out / "support.npz", allow_pickle=False) as support,
    ):
        keys = {k[:-3] for k in meshes if k.endswith("__v")}
        if not keys or keys != {k[:-3] for k in meshes if k.endswith("__f")}:
            raise ValueError("Missing vertex or face arrays")
        for key in sorted(keys):
            title = label(key)
            verts = meshes[key + "__v"].astype("<f4")
            faces = meshes[key + "__f"]
            code = support[key]
            shift = support[key + "__shift"].astype("<f4")
            mm = distances[key].astype("<f4")
            n = len(verts)
            if n < 3 or verts.shape != (n, 3) or not np.isfinite(verts).all():
                raise ValueError("Invalid LPS coordinates")
            if (
                faces.shape != (len(faces), 3)
                or not len(faces)
                or faces.dtype.kind not in "iu"
                or faces.min() < 0
                or faces.max() >= n
            ):
                raise ValueError("Invalid indexed triangles")
            if (
                any(a.shape != (n,) for a in [code, shift, mm])
                or code.dtype != np.uint8
                or code.max() > 3
                or not np.isfinite(shift).all()
                or not np.isfinite(mm).all()
                or mm.min() < 0
            ):
                raise ValueError("Invalid vertex evidence")
            raw = (
                verts.tobytes()
                + np.diff(faces.astype("<i4").ravel(), prepend=np.int32(0)).astype("<i4").tobytes()
            )
            raw += mm.tobytes() + shift.tobytes() + code.tobytes()
            parts.append(
                {"key": key, "label": title, "n": n, "m": len(faces), "buffer": compressed(raw)}
            )
    return parts


def pack(out):
    parts = inputs(out)
    modules = [
        compressed((THREE / f).read_bytes())
        for f in ["three.core.js", "three.module.js", "addons/controls/OrbitControls.js"]
    ]
    html = (HERE / "inspect_web.html").read_text()
    html = html.replace("<!--LICENSE-->", "<!--\n" + (THREE / "LICENSE").read_text() + "\n-->")
    html = html.replace("/*SCRIPT*/", (HERE / "inspect_web.js").read_text()).replace(
        "/*MODULES*/", json.dumps(modules)
    )
    html = html.replace(
        "<!--PARTS-->", json.dumps(parts, separators=(",", ":")).replace("<", r"\u003c")
    )
    dest = out / "inspect.html"
    with tempfile.NamedTemporaryFile("w", dir=out, encoding="utf-8", delete=False) as tmp:
        tmp.write(html)
    Path(tmp.name).replace(dest)
    write_sidecar(dest)
    print("Packed", len(parts), "meshes for inspection")
    return dest


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    pack(p.parse_args().out)
