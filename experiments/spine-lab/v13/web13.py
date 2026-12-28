"""Pack three exclusive disc interpretations and two contexts for offline MRI review."""

import base64
import re
import sys

import numpy as np
from prepare13 import HERE, document, folder, sealed, surfaces

# isort: split
from web12 import LAB, THREE, bounds, build_parts, compressed, encode, paths

from trasluz.core.hashing import write_sidecar
from trasluz.simulate.section import Plane, contours


def states(out):
    g = document(out / "guide.json")
    opened = document(out / "reopened.json")
    if not opened["intersections"]["passed"] or opened["hash"] != sealed(out / "anatomia.blend"):
        raise ValueError("Reopened scene required")
    for name, digest in opened["inputs"].items():
        if sealed(out / name) != digest:
            raise ValueError("Scene input changed")
    meshes = surfaces(out / "assembly.npz") | surfaces(out / "detail.npz")
    before = surfaces(out / "reference.npz")
    after = surfaces(out / "envelope.npz")
    return g, {k: [before[k], m, after[k]] if k in before else [m] for k, m in meshes.items()}


def cuts(out, source=states):
    guide, items = source(out)
    labels = guide["parts"] | guide.get("detail", guide.get("alternate", {}))
    cards = document(out / "cards.json")
    reg = document(out / "registration.json")
    boxes = {k: [bounds(m, m) for m in variants] for k, variants in items.items()}
    idx = {r["file"]: i for i, r in enumerate(guide["cards"], 1)}
    for c in cards:
        if not c["accepted"]:
            c.pop("matrix", None)
            continue
        p = Plane(
            np.empty(c["size"], "u1"),
            np.asarray(c["matrix"]),
            reg["stacks"][c["series"]]["thickness"],
        )
        normal, offset = p.index[2, :3], p.index[2, 3]
        lines = {}
        for k, series in items.items():
            found = []
            for mesh, (centre, radius) in zip(series, boxes[k], strict=True):
                if abs(centre @ normal + offset) > radius @ abs(normal) + 1e-6:
                    found.append([])
                    continue
                cut = paths if labels[k]["open"] else contours
                found.append([line.round(3).ravel().tolist() for line in cut(mesh, p)])
            if any(found):
                lines[k] = found
        c.update(
            inv=p.index[:3].tolist(), pitch=p.pitch.tolist(), plane=idx[c["file"]], lines=lines
        )
    path = out / "cuts.txt"
    path.write_text(compressed(encode(cards).encode()))
    write_sidecar(path)
    print("Native cuts", len(idx), flush=True)


def pack(out):
    guide, items = states(out)
    meta = guide["parts"] | guide["detail"]
    main = {k: s[0] if len(s) == 1 else s[1] for k, s in items.items()}
    packed = build_parts(meta, main, main)
    for k, d in packed.items():
        for prop in ("layer", "origin", "scope", "open"):
            d[prop] = meta[k][prop]
        if len(items[k]) == 3:
            d["alternates"] = [compressed(m.points.astype("<f4").tobytes()) for m in items[k][::2]]
            d["related"] = meta[k]["related"]
        d["context"] = 1 if k in guide["detail"] else 0 if k in guide["broad"] else -1
    path = out / "packed.txt"
    path.write_text(encode({"parts": packed, "home": guide["home"], "title": "Disc review"}))
    write_sidecar(path)


def render(out):
    for name in ("packed.txt", "cuts.txt"):
        sealed(out / name)
    frames = {}
    for c in document(out / "cards.json"):
        f = out / c["file"]
        sealed(f)
        frames[f.name] = base64.b64encode(f.read_bytes()).decode("ascii")
    mods = [
        compressed((THREE / f).read_bytes())
        for f in ("three.core.js", "three.module.js", "addons/controls/OrbitControls.js")
    ]
    data = {
        "FRAMES": encode(frames),
        "LICENSE": (THREE / "LICENSE").read_text(),
        "MODULES": encode(mods),
        "INFO": (out / "packed.txt").read_text(),
        "SECTIONS": (out / "cuts.txt").read_text(),
        "LOADER": (LAB / "v7/viewer.js").read_text().split("  const meta=JSON.parse")[0],
    }
    page = re.sub("%%([A-Z]+)%%", lambda m: data[m[1]], (HERE / "viewer13.html").read_text())
    dest = out / "viewer.html"
    dest.write_text(page)
    write_sidecar(dest)
    print("Offline viewer bytes", dest.stat().st_size)


if __name__ == "__main__":
    for mode in sys.argv[2:]:
        {"cuts": cuts, "pack": pack, "render": render}[mode](folder(sys.argv[1]))
