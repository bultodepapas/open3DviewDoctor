"""Offline GOLD viewer with model-to-model distances on frozen disc vertices."""

import base64
import json
import os
import re
import sys
from pathlib import Path
from statistics import fmean

import numpy as np
from decide_gold import frozen
from publish import past
from reference import CORE, DISCS, LAB, LEVELS, TEST, document, sealed, surfaces

# isort: split
from benchmark import ALIASES
from viewer.pack import THREE, compressed
from web12 import paths

from trasluz.core.coords import gltf_m_to_lps_mm
from trasluz.core.hashing import write_sidecar
from trasluz.export import read_glb
from trasluz.mesh import TriangleMesh
from trasluz.mesh.distance import distance_to_surface
from trasluz.simulate.section import Plane, contours

HERE = Path(__file__).resolve().parent


def summary(table, offset=None):
    scores = []
    total = 0
    for part in DISCS:
        cells = []
        for series in table.values():
            if part not in series:
                continue
            row = series[part]
            value = row["means"] if offset is None else row["sensitivity"][offset]
            if not value:
                continue
            total += len(row["common" if offset is None else "depth_common"])
            cells.append(value)
        scores.append({k: fmean(d[k] for d in cells) for k in ("assembly", "gold")})
    return {
        "rows": scores,
        "pairs": total,
        "mean": {k: fmean(d[k] for d in scores) for k in ("assembly", "gold")},
    }


def review_planes(table):
    """Go directly to the lowest paired change, without changing any selection."""
    planes = []
    for key in DISCS:
        change, name, number = min(
            (scores["gold"][str(i)] - scores["assembly"][str(i)], name, i)
            for name, rows in table.items()
            if key in rows
            for scores in [rows[key]["scores"]["0"]]
            for i in rows[key]["common"]
        )
        planes.append({"change": change, "series": name, "number": number})
    return planes


def pack(out, base, v15, v16):
    rec = frozen(out)
    export = document(out / "gold-export.json")
    if (
        export["glb"] != sealed(out / "gold.glb")
        or export["scene"] != sealed(out / "gold.blend")
        or rec["source"] != sealed(base / "manifest.json")
    ):
        raise ValueError("Re-export required")
    metrics = document(out / "comparison.json")
    tested = document(out / "test-check.json")
    data = {
        "discs": DISCS,
        "levels": LEVELS,
        "core": CORE,
        "ref": {},
        "others": {},
        "cards": [],
        "metrics": metrics,
        "test": summary(tested),
        "depth": {k: summary(tested, k) for k in ("-0.25", "0", "0.25")},
        "verdicts": document(out / "decisions.json"),
    }
    all_parts = surfaces(out / "gold.npz")
    guide = document(out / "guide.json")
    meta = guide["parts"]

    def buf(m):
        return [
            len(m.points),
            compressed(m.points.astype("<f4").tobytes() + m.triangles.astype("<u4").tobytes()),
        ]

    meshes = {}
    for key, m in all_parts.items():
        d = meta[key]
        data["ref"][key] = {
            "buf": buf(m),
            "color": d["color"],
            "layer": d["layer"],
            "kind": d["kind"],
            "partial": d["clipped"],
            "inferred": key in guide["context"],
        }
        meshes[key] = m
    for code, path, src in past(base, v15, v16):
        if (
            src != rec["volume"]
            or metrics[code]["reference_sha256"] != export["glb"]
            or metrics[code]["candidate_sha256"] != sealed(path)
        ):
            raise ValueError("Stale comparison")
        nodes, _ = read_glb(path)
        variant = {}
        for name, node in nodes.items():
            key = ALIASES.get(name, name)
            if key not in DISCS:
                continue
            m = TriangleMesh(gltf_m_to_lps_mm(node.points), node.triangles)
            delta = distance_to_surface(all_parts[key].points, m)
            variant[key] = {"buf": buf(m), "dist": compressed(delta.astype("<f4").tobytes())}
            meshes[code + "/" + key] = m
        data["others"][code] = variant
    boxes = {k: (m.points.min(0), m.points.max(0)) for k, m in meshes.items()}
    images = document(out / "cards.json")
    stack = document(out / "registration.json")["stacks"]
    refs = [np.concatenate([all_parts[d].points for d in DISCS])] + [
        all_parts[k].points for k in DISCS
    ]
    for number, c in enumerate((c for c in images if c["accepted"]), 1):
        name = c["series"]
        p = Plane(np.empty((1, 1)), np.asarray(c["matrix"]), stack[name]["thickness"])
        normal, offset = p.index[2, :3], p.index[2, 3]
        lines = {}
        for key, m in meshes.items():
            lo, hi = boxes[key]
            if abs((lo + hi) @ normal / 2 + offset) > (hi - lo) @ abs(normal) / 2 + 1e-5:
                continue
            draw = paths if meta.get(key, {}).get("open") else contours
            cut = [xy.round(2).ravel().tolist() for xy in draw(m, p)]
            if cut:
                lines[key] = cut
        frames = []
        for i, ref in enumerate(refs):
            xy = p.to_plane(ref)[:, :2]
            pad = (17 if i else 21) / p.pitch
            frames.append([*(xy.min(0) - pad), *(np.ptp(xy, axis=0) + 2 * pad)])
        data["cards"].append(
            {
                "img": base64.b64encode((out / c["file"]).read_bytes()).decode("ascii"),
                "name": name,
                "number": number,
                "s": c["slice"],
                "test": name in TEST,
                "frames": frames,
                "lines": lines,
                "ratio": float(p.pitch[1] / p.pitch[0]),
                "matrix": p.to_mm.tolist(),
            }
        )
        if number % 20 == 0:
            print(number, "planes", flush=True)
    # Individual mesh buffers decompress on demand. Compress only the section paths here.
    for c in data["cards"]:
        c["lines"] = compressed(
            json.dumps(c["lines"], allow_nan=False, separators=(",", ":")).encode()
        )
    target = out / "browser-data.json"
    with target.open("x") as handle:
        json.dump(data, handle, separators=(",", ":"), allow_nan=False)
    write_sidecar(target)
    print("Pack", target.stat().st_size, flush=True)


def render(out, *, correction=False):
    if not correction and (out / "release.json").exists():
        raise ValueError("Use a new private folder for a new edition")
    sealed(out / "browser-data.json")
    planes = review_planes(document(out / "test-check.json"))
    if any(r["series"] not in TEST for r in planes):
        raise ValueError("Unexpected review series")
    data = {
        "REVIEW": json.dumps(planes, allow_nan=False),
        "DATA": (out / "browser-data.json").read_text(),
        "LICENSE": (THREE / "LICENSE").read_text(),
        "MODULES": json.dumps(
            [
                compressed((THREE / f).read_bytes())
                for f in ("three.core.js", "three.module.js", "addons/controls/OrbitControls.js")
            ]
        ),
        "LOADER": (LAB / "v7/viewer.js").read_text().split("  const meta=JSON.parse")[0],
    }
    if "</script" in data["DATA"].lower():
        raise ValueError("Unsafe embedded string")
    page = re.sub("%%([A-Z]+)%%", lambda m: data[m[1]], (HERE / "gold.html").read_text())
    target = out / ("review-corrected.html" if correction else "index.html")
    if correction and target.exists():
        raise FileExistsError(target.name)
    target.write_text(page)
    write_sidecar(target)


if __name__ == "__main__":
    os.umask(0o077)
    if len(sys.argv) == 3 and sys.argv[1] == "--correct":
        from seal_gold import check

        check(Path(sys.argv[2]))
        render(Path(sys.argv[2]), correction=True)
    elif len(sys.argv) > 2:
        pack(*map(Path, sys.argv[1:]))
    else:
        render(Path(sys.argv[1]))
