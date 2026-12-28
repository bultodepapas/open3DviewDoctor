"""Offline layered surface and native section inspector for paired open and closed meshes."""

import base64
import re
import sys

import numpy as np
from stage12 import HERE, LAB, document, folder, sealed, surfaces

# isort: split
from viewer.pack import THREE, compressed
from web11 import bounds, build_parts, encode

from trasluz.core.hashing import write_sidecar
from trasluz.simulate.section import Plane, contours


def paths(mesh, plane):
    """Join triangle crossings on shared edges. Preserve gaps at open scan boundaries."""
    uv = plane.to_plane(mesh.points)
    dist = uv[:, 2] + 1.7e-7
    t = mesh.triangles
    flags = dist[t] > 0
    hit = t[flags.any(1) & ~flags.all(1)]
    if not len(hit):
        return []
    a, b = hit, np.roll(hit, -1, axis=1)
    use = (dist[a] > 0) != (dist[b] > 0)
    i, j = a[use].astype(np.int64), b[use].astype(np.int64)
    n = len(dist)
    key, idx = np.unique(np.minimum(i, j) * n + np.maximum(i, j), return_inverse=True)
    first, second = key // n, key % n
    w = dist[first] / (dist[first] - dist[second])
    pts = uv[first, :2] + w[:, None] * (uv[second, :2] - uv[first, :2])
    neighbors = [set() for _ in key]
    for p, q in idx.reshape(-1, 2):
        neighbors[p].add(int(q))
        neighbors[q].add(int(p))
    if any(len(adj) > 2 for adj in neighbors):
        raise ValueError("Non-manifold cut")
    chains = []
    seeds = sorted(range(len(key)), key=lambda i: len(neighbors[i]))
    for start in seeds:
        if not neighbors[start]:
            continue
        line = [start]
        while neighbors[line[-1]]:
            u = line[-1]
            v = min(neighbors[u])
            neighbors[u].remove(v)
            neighbors[v].remove(u)
            line.append(v)
        chains.append(pts[line])
    return chains


def cuts(out):
    meshes = surfaces(out / "assembly.npz")
    guide = document(out / "guide.json")
    cards = document(out / "cards.json")
    reg = document(out / "registration.json")
    boxes = {k: bounds(m, m) for k, m in meshes.items()}
    idx = {r["file"]: i for i, r in enumerate(guide["cards"], 1)}
    for c in cards:
        sealed(out / c["file"])
        if not c["accepted"]:
            c.pop("matrix", None)
            continue
        p = Plane(
            np.empty(c["size"], "u1"),
            np.array(c["matrix"]),
            reg["stacks"][c["series"]]["thickness"],
        )
        normal, offset = p.index[2, :3], p.index[2, 3]
        lines = {}
        for k, (center, radius) in boxes.items():
            if abs(center @ normal + offset) > radius @ abs(normal) + 1e-6:
                continue
            func = paths if guide["parts"][k]["open"] else contours
            found = [line.round(2).ravel().tolist() for line in func(meshes[k], p)]
            if found:
                lines[k] = [found, None]
        c.update(
            inv=p.index[:3].tolist(), pitch=p.pitch.tolist(), plane=idx[c["file"]], lines=lines
        )
    path = out / "cuts.txt"
    path.write_text(compressed(encode(cards).encode()))
    write_sidecar(path)
    print("Verified planes and contours", len(cards), flush=True)


def pack(out):
    meshes = surfaces(out / "assembly.npz")
    g = document(out / "guide.json")
    parts = build_parts(g["parts"], meshes, meshes)
    for k, d in parts.items():
        for prop in ("layer", "origin", "open", "scope"):
            d[prop] = g["parts"][k][prop]
    title = "Muscle envelopes" if g.get("retired") else "Anatomy by layer"
    info = {"parts": parts, "home": g["home"], "title": title}
    enc = encode(info)
    path = out / "packed.txt"
    path.write_text(enc)
    write_sidecar(path)


def render(out):
    for name in ("packed.txt", "cuts.txt"):
        sealed(out / name)
    modules = [
        compressed((THREE / f).read_bytes())
        for f in ("three.core.js", "three.module.js", "addons/controls/OrbitControls.js")
    ]
    intro = (LAB / "v7/viewer.js").read_text().split("  const meta=JSON.parse")[0]
    info = document(out / "packed.txt")
    junctions = out / "contacts" / "metrics.json"
    parts = document(junctions)["interfaces"] if junctions.exists() else {}
    for k, d in parts.items():
        info["parts"][d["source_disc"]].setdefault("related", []).extend((d["source_bone"], k))
    frames = {}
    for row in document(out / "cards.json"):
        p = out / row["file"]
        sealed(p)
        frames[p.name] = base64.b64encode(p.read_bytes()).decode("ascii")
    tokens = {
        "FRAMES": encode(frames),
        "LICENSE": (THREE / "LICENSE").read_text(),
        "MODULES": encode(modules),
        "INFO": encode(info),
        "SECTIONS": (out / "cuts.txt").read_text(),
        "LOADER": intro,
    }
    html = re.sub("%%([A-Z]+)%%", lambda m: tokens[m[1]], (HERE / "viewer12.html").read_text())
    path = out / "viewer.html"
    path.write_text(html)
    write_sidecar(path)
    print("Offline anatomy viewer", len(html))


if __name__ == "__main__":
    for mode in sys.argv[2:]:
        {"cuts": cuts, "pack": pack, "render": render}[mode](folder(sys.argv[1]))
