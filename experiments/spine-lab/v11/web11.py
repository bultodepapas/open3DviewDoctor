"""Package two verified mesh endpoints and native image sections for a private offline review."""

import argparse
import json
import re
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
LAB = HERE.parent
sys.path.insert(0, str(LAB))
from viewer.pack import THREE, compressed

from trasluz.core.hashing import sidecar_path, verify_sidecar, write_sidecar
from trasluz.mesh.surface import TriangleMesh
from trasluz.simulate.section import Plane, contours


def sealed(path):
    if any(p.is_symlink() or not p.is_file() for p in (path, sidecar_path(path))):
        raise ValueError("Expected a local file with a checksum")
    return verify_sidecar(path)


def document(path):
    sealed(path)
    return json.loads(path.read_text(encoding="utf-8"))


def encode(data):
    # The block lives inside an HTML script. Labels are always applied as text.
    return json.dumps(data, separators=(",", ":"), allow_nan=False).replace("<", r"\u003c")


def surfaces(path):
    sealed(path)
    result = {}
    with np.load(path, allow_pickle=False) as archive:
        for name in archive:
            if not name.endswith("__v"):
                continue
            key = name[:-3]
            if not re.fullmatch(r"[A-Za-z0-9_.-]+", key) or key == "__proto__":
                raise ValueError("Invalid part key")
            vertices, faces = archive[name], archive[key + "__f"]
            if not len(vertices) or not len(faces) or faces.dtype.kind not in "iu":
                raise ValueError("Invalid mesh or triangle indices")
            result[key] = TriangleMesh(vertices, faces)
    return result


def build_parts(guide, first, second):
    if not first or not first.keys() == second.keys() == guide.keys():
        raise ValueError("Both passes and the guide must cover the same parts")
    data = {}
    for key, a in first.items():
        b = second[key]
        if a.points.shape != b.points.shape or not np.array_equal(a.triangles, b.triangles):
            raise ValueError("Indexed correspondence was lost between passes")
        # Compute differences before display quantization. A stationary part needs one buffer.
        motion = np.linalg.norm(b.points - a.points, axis=1)
        peak = int(np.argmax(motion))
        changed = bool(motion[peak] > 0)
        raw = a.points.astype("<f4").tobytes()
        if changed:
            raw += b.points.astype("<f4").tobytes() + motion.astype("<f4").tobytes()
        raw += a.triangles.astype("<u4").tobytes()
        d = guide[key]
        color = np.asarray(d["color"], dtype=float)
        if color.shape != (3,) or not np.all((color >= 0) & (color <= 1)):
            raise ValueError("Part colors must be sRGB triples")
        data[key] = {
            "label": d["label"],
            "kind": d["kind"],
            "color": "#" + "".join(f"{round(x * 255):02x}" for x in color),
            "target": bool(d["target"]),
            "clipped": bool(d["clipped"]),
            "changed": changed,
            "peak": peak,
            "maximum": float(motion[peak]),
            "n": len(a.points),
            "data": compressed(raw),
        }
    return data


def bounds(a, b):
    lo = np.minimum(a.points.min(axis=0), b.points.min(axis=0))
    hi = np.maximum(a.points.max(axis=0), b.points.max(axis=0))
    return (lo + hi) / 2, (hi - lo) / 2


def intersect(plane, boxes, first, second, parts):
    # The card PNG has been transposed to place index zero along its horizontal axis.
    # Retain that order for the contours and use pixel centres in the canvas renderer.
    def paths(mesh):
        return [line.round(3).ravel().tolist() for line in contours(mesh, plane)]

    normal = plane.index[2, :3]
    offset = plane.index[2, 3]
    lines = {}
    for key, (center, radius) in boxes.items():
        if abs(center @ normal + offset) > radius @ abs(normal) + 1e-6:
            continue
        old = paths(first[key])
        new = paths(second[key]) if parts[key]["changed"] else None
        if old or new:
            lines[key] = [old, new]
    return lines


def build_sections(folder, guide, first, second, parts):
    boxes = {key: bounds(a, second[key]) for key, a in first.items()}
    sources = document(folder / "cards.json")
    registration = folder / "registration.json"
    meta = document(registration) if registration.exists() else {}
    packed = {row["file"]: (i, row) for i, row in enumerate(guide.get("cards", []), 1)}
    cards, series, seen = [], {}, set()
    for item in sources:
        file = item["file"]
        if not re.fullmatch(r"[a-zA-Z0-9_.-]+\.png", file):
            raise ValueError("Expected a local image basename")
        sealed(folder / file)
        with Image.open(folder / file) as image:
            if image.format != "PNG" or list(image.size) != item["size"]:
                raise ValueError("Card dimensions do not match the pixel grid")
            image.verify()
        card = {k: item[k] for k in ("series", "label", "slice", "size", "file", "accepted")}
        key, number, linked = card["series"], card["slice"], card["accepted"]
        if not isinstance(linked, bool) or not isinstance(number, int) or number < 1:
            raise ValueError("Expected a registration flag and one-based slice number")
        if (key, number) in seen or linked != series.setdefault(key, linked):
            raise ValueError("Duplicate slice or inconsistent series registration")
        seen.add((key, number))
        series_data = meta.get("stacks", {}).get(key, {})
        if series_data.get("accepted", linked) != linked:
            raise ValueError("Card disagrees with the registration record")
        if linked:
            matrix = np.asarray(item["matrix"], dtype=float)
            if (
                matrix.shape != (4, 4)
                or not np.isfinite(matrix).all()
                or not np.allclose(matrix[3], [0, 0, 0, 1])
                or abs(np.linalg.det(matrix)) < 1e-10
            ):
                raise ValueError("Invalid pixel-to-world matrix")
            if "cards" in guide:
                index, ref = packed.pop(file)
                if ref["size"] != card["size"] or not np.allclose(
                    ref["matrix"], matrix, rtol=0, atol=1e-7
                ):
                    raise ValueError("Image and Blender plane disagree")
                card["plane"] = index
            # Only centre planes are intersected. Do not infer slice thickness from spacing.
            thickness = series_data.get("thickness")
            plane = Plane(np.empty(item["size"], dtype="u1"), matrix, thickness or 0.0)
            card.update(
                matrix=matrix.tolist(),
                inv=plane.index[:3].tolist(),
                lines=intersect(plane, boxes, first, second, parts),
                pitch=plane.pitch.tolist(),
            )
        cards.append(card)
    if packed or not any(series.values()):
        raise ValueError("Missing registered image planes")
    home = guide.get("home") or meta.get("home") or next(k for k, v in series.items() if v)
    if not series.get(home):
        raise ValueError("The initial image series must be linked")
    return compressed(encode(cards).encode()), home


def render(info, sections):
    modules = [
        compressed((THREE / name).read_bytes())
        for name in ("three.core.js", "three.module.js", "addons/controls/OrbitControls.js")
    ]
    intro, marker, _ = (LAB / "v7/viewer.js").read_text().partition("  const meta=JSON.parse")
    if not marker:
        raise ValueError("Missing offline module loader")
    tokens = {
        "LICENSE": (THREE / "LICENSE").read_text(),
        "MODULES": encode(modules),
        "INFO": encode(info),
        "SECTIONS": sections,
        "LOADER": intro,
    }
    return re.sub(
        r"%%([A-Z]+)%%",
        lambda match: tokens[match[1]],
        (HERE / "viewer11.html").read_text(encoding="utf-8"),
    )


def build(folder, replace=False):
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError("Use an existing private output directory")
    for name in ("cuts.txt", "viewer.html"):
        path = folder / name
        if any(p.exists() or p.is_symlink() for p in (path, sidecar_path(path))):
            if not replace:
                raise FileExistsError("Use --replace to rebuild existing verified outputs")
            sealed(path)
    guide = document(folder / "guide.json")
    first = surfaces(folder / "baseline.npz")
    second = surfaces(folder / "candidate.npz")
    parts = build_parts(guide["parts"], first, second)
    sections, home = build_sections(folder, guide, first, second, parts)
    info = {"parts": parts, "home": home, "title": guide.get("title") or "Surface review"}
    page = render(info, sections)
    with tempfile.TemporaryDirectory(dir=folder) as temporary:
        for name, text in (("cuts.txt", sections), ("viewer.html", page)):
            path = Path(temporary) / name
            path.write_text(text, encoding="utf-8")
            path.chmod(0o600)
            write_sidecar(path)
            path.replace(folder / name)
            sidecar_path(path).replace(sidecar_path(folder / name))
    print("Offline sections and viewer written with checksums.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--replace", action="store_true")
    options = parser.parse_args()
    build(options.folder, options.replace)
