"""Local comparative MRI viewer. All geometry and cutting planes stay in LPS mm."""

import base64
import json
import os
import re
import sys
from collections import defaultdict
from pathlib import Path
from urllib.parse import quote

import numpy as np
from decide_gold import frozen
from reference import BONES, CORE, DISCS, LAB, LEVELS, document, sealed, surfaces
from rescan import NEURAL, PARITY, TARGETS

# isort: split
from viewer.pack import THREE, compressed
from web12 import paths

from trasluz.core.hashing import write_sidecar
from trasluz.simulate.section import Plane, contours

HERE = Path(__file__).resolve().parent


def serial(data):
    return json.dumps(data, allow_nan=False, separators=(",", ":"), ensure_ascii=False)


def reports(out):
    rows = {}
    for k in TARGETS:
        val = document(out / ("audit-" + k + ".json"))
        options = []
        for name, entry in val["series"].items():
            scores = entry["scores"]
            for s in entry["common"]:
                if s < 1:
                    raise ValueError("Expected one-based slice number")
                options.append((scores["next"][str(s)] - scores["prior"][str(s)], name, s))
        rows[k] = {
            "scores": val["mean"],
            "n": val["pairs"],
            "worst": min(options) if options else None,
        }
    return rows


def pack(out):
    info = frozen(out)
    guide = document(out / "guide.json")
    now = surfaces(out / "gold.npz")
    prior = surfaces(out / "prior.npz")
    meta = guide["parts"]
    reg = document(out / "registration.json")["stacks"]
    marks = document(out / "marks.json")
    db = {
        "discs": DISCS,
        "bones": BONES,
        "core": CORE,
        "levels": LEVELS,
        "neural": NEURAL,
        "targets": TARGETS,
        "ref": {},
        "cards": [],
        "scores": reports(out),
        "selection": document(out / "choice.json")["models"],
        "marks": marks["items"],
        "counts": marks["counts"],
        "assembly": info["assembly"],
        "prior": info["prior"],
        "review": info["marks"],
    }
    meshes = {}
    for k, m in now.items():
        old = prior[k]
        if not np.array_equal(m.triangles, old.triangles):
            raise ValueError("Index changed")
        edited = not np.array_equal(m.points, old.points)
        if edited != (k in info["changed"]):
            raise ValueError("Changed part mismatch")
        raw = m.points.astype("<f4").tobytes() + m.triangles.astype("<u4").tobytes()
        if edited:
            raw += old.points.astype("<f4").tobytes()
        db["ref"][k] = {
            "n": len(m.points),
            "f": len(m.triangles),
            "buf": compressed(raw),
            "changed": edited,
            **{p: meta[k][p] for p in ("color", "layer", "kind", "clipped", "open")},
        }
        meshes[k] = m
        if edited:
            meshes["old/" + k] = old
    boxes = {k: (m.points.min(0), m.points.max(0)) for k, m in meshes.items()}
    grouped = defaultdict(list)
    for item in marks["items"]:
        grouped[item["card"]].append(item)
    for i, c in enumerate(guide["cards"], 1):
        s = c["series"]
        p = Plane(np.empty((1, 1)), np.asarray(c["matrix"]), reg[s]["thickness"])
        normal, offset = p.index[2, :3], p.index[2, 3]
        lines = {}
        for key, m in meshes.items():
            lo, hi = boxes[key]
            if abs((lo + hi) @ normal / 2 + offset) > (hi - lo) @ abs(normal) / 2 + 1e-5:
                continue
            cut = paths if meta[key.removeprefix("old/")]["open"] else contours
            xy = [x.round(3).ravel().tolist() for x in cut(m, p)]
            if xy:
                lines[key] = xy
        loops = []
        for marker in grouped[i]:
            uv = p.to_plane(np.array(marker["xyz"]))
            if (
                not np.allclose(uv[:, 2], 0, atol=1e-5)
                or marker["series"] != s
                or marker["slice"] != c["slice"]
            ):
                raise ValueError("Misplaced outline")
            loops.append(uv[:, :2].ravel().tolist())
        data = (out / c["file"]).read_bytes()
        db["cards"].append(
            {
                "i": i,
                "series": s,
                "s": c["slice"],
                "matrix": c["matrix"],
                "audit": (c["slice"] - 1) % 2 != PARITY[s],
                "pitch": p.pitch.tolist(),
                "pic": base64.b64encode(data).decode("ascii"),
                "loops": loops,
                "lines": compressed(serial(lines).encode()),
            }
        )
        if i % 20 == 0:
            print(i, "registered planes", flush=True)
    target = out / "browser-data.json"
    with target.open("x") as f:
        f.write(serial(db))
    write_sidecar(target)


def page(out, *, companion=False):
    template = (HERE / "compare02.html").read_text()
    third = not companion and document(out / "gold.json").get("edition") == "GOLD 03"
    if third:
        from edition3 import template03

        template = template03(template)
    if companion:
        # The isolated copy lives in a new sibling directory. Keep downloads linked
        # to the originals without copying them or changing in-page navigation.
        prefix = "../" + quote(out.name, safe="") + "/"
        template = re.sub(
            r'href="(gold\.glb|gold\.blend|gold\.png|neural\.png|README\.md)"',
            lambda m: f'href="{prefix}{m[1]}"',
            template,
        )
    subs = {
        "HEAD": (HERE / "gold.html")
        .read_text()
        .split("</style>")[0]
        .replace("GOLD 01", "GOLD 03" if third else "GOLD 02"),
        "DATA": (out / "browser-data.json").read_text(),
        "LICENSE": (THREE / "LICENSE").read_text(),
        "MODULES": serial(
            [
                compressed((THREE / f).read_bytes())
                for f in ("three.core.js", "three.module.js", "addons/controls/OrbitControls.js")
            ]
        ),
        "LOADER": (LAB / "v7/viewer.js").read_text().split("  const meta=JSON.parse")[0],
    }
    if "</script" in subs["DATA"].lower():
        raise ValueError("Unexpected script")
    return re.sub("%%([A-Z]+)%%", lambda x: subs[x[1]], template)


def render(out):
    if (out / "release.json").exists():
        raise ValueError("Frozen edition")
    sealed(out / "browser-data.json")
    path = out / "index.html"
    path.write_text(page(out))
    write_sidecar(path)


def desktop(out, destination):
    """Create a standalone companion without ever editing a frozen edition."""
    if out.is_symlink() or out.resolve().parent != destination.resolve().parent:
        raise ValueError("Choose a new sibling directory")
    release = document(out / "release.json")
    if release.get("edition") != "GOLD 02" or release["files"]["browser-data.json"] != sealed(
        out / "browser-data.json"
    ):
        raise ValueError("Expected the sealed GOLD 02 display payload")
    text = page(out, companion=True)
    destination.mkdir(mode=0o700)
    path = destination / "index.html"
    with path.open("x") as output:
        output.write(text)
    write_sidecar(path)


if __name__ == "__main__":
    os.umask(0o077)
    if sys.argv[1] == "desktop":
        desktop(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        {"pack": pack, "render": render}[sys.argv[1]](Path(sys.argv[2]))
