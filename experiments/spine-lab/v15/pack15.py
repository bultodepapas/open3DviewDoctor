"""Offline twin view. Mesh buffers come from the round-tripped GLBs."""

import argparse
import base64
import gzip
import json
import os
import re
import sys
from pathlib import Path

import numpy as np
from evaluate import bound
from produce import CODES, HERE, audit, read, save, world
from session import VISIBLE, inputs

from trasluz.core.hashing import verify_sidecar, write_sidecar
from trasluz.simulate.section import Plane, contours

sys.path.insert(0, str(HERE.parent))
from viewer.pack import THREE, compressed


def buffers(mesh):
    data = mesh.points.astype("<f4").tobytes() + mesh.triangles.astype("<u4").tobytes()
    encoded = compressed(data)
    if gzip.decompress(base64.b64decode(encoded)) != data:
        raise ValueError("Corrupt payload")
    return [len(mesh.points), encoded]


def make(base, root):
    models = bound(root, base)
    metrics = read(root / "scores.json")
    verify_sidecar(root / "scores.json")
    if verify_sidecar(base / "manifest.json") != metrics["reference"]:
        raise ValueError("Reference changed")
    for c in CODES:
        if verify_sidecar(root / c / "checked.json") != metrics["checks"][c]:
            raise ValueError("Scores no longer match")
    steps = {}
    for i in range(5):
        models[str(i)] = world(
            read(root / "D" / f"step-{i + 1}.json"),
            np.array(read(root / "D/checked.json")["affine"]),
        )
        checks = audit(models[str(i)], set())
        if not checks["passed"]:
            raise ValueError(checks["failures"])
        steps[str(i)] = checks
    save(root / "draft-checks.json", steps)
    data = {
        "models": {c: {k: buffers(m) for k, m in group.items()} for c, group in models.items()},
        "metrics": metrics,
        "images": [],
    }
    cards = inputs(base)
    stack = read(base / "registration.json")["stacks"]
    for (name, s), card in cards.items():
        if name not in ("source", "fit3", "fit4", "fit5"):
            continue
        f = base / card["file"]
        if verify_sidecar(f) != read(base / "manifest.json")["files"][f.name]:
            raise ValueError("Unbound image")
        p = Plane(np.zeros((1, 1)), np.asarray(card["matrix"]), stack[name]["thickness"])
        lines = {}
        for code, parts in models.items():
            lines[code] = {}
            for k, m in parts.items():
                paths = [xy.round(3).ravel().tolist() for xy in contours(m, p)]
                if paths:
                    lines[code][k] = paths
        shown = name == "source" and s - 1 - stack[name]["planes"] // 2 in VISIBLE
        data["images"].append(
            {
                "name": name,
                "i": s,
                "seen": shown,
                "lines": lines,
                "image": base64.b64encode(f.read_bytes()).decode("ascii"),
            }
        )
    (root / "payload.gz").write_bytes(
        gzip.compress(
            json.dumps(data, allow_nan=False, separators=(",", ":")).encode(),
            compresslevel=3,
            mtime=0,
        )
    )
    write_sidecar(root / "payload.gz")


def render(root):
    verify_sidecar(root / "payload.gz")
    for i in range(5):
        folder = root / "D" / f"review-{i}"
        verify_sidecar(folder / "checked.json")
        ck = read(folder / "checked.json")
        if (
            ck["source"] != verify_sidecar(root / "D" / f"step-{i + 1}.json")
            or not ck["checks"]["passed"]
        ):
            raise ValueError("Changed draft")
        for name in ("scene.blend", "model.glb"):
            if ck["inputs"][name] != verify_sidecar(folder / name):
                raise ValueError("Changed draft export")
    data = {
        "REPORT": json.dumps((root / "README.md").is_file()),
        "LICENSE": (THREE / "LICENSE").read_text(),
        "MODULES": json.dumps(
            [
                compressed((THREE / f).read_bytes())
                for f in ["three.core.js", "three.module.js", "addons/controls/OrbitControls.js"]
            ]
        ),
        "LOADER": (HERE.parent / "v7/viewer.js").read_text().split("  const meta=JSON.parse")[0],
        "DATA": base64.b64encode((root / "payload.gz").read_bytes()).decode("ascii"),
    }
    out = root / "index.html"
    page = re.sub("%%([A-Z]+)%%", lambda m: data[m[1]], (HERE / "compare.html").read_text())
    out.write_text(page)
    write_sidecar(out)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("base", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("--html-only", action="store_true")
    args = parser.parse_args()
    if not args.html_only:
        make(args.base, args.root)
    render(args.root)
