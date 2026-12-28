"""Make a candidate for separate public review. Does not publish or touch the source."""

import argparse
import base64
import gzip
import json
import os
import subprocess
import sys
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image, ImageDraw
from scipy.spatial import ConvexHull

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "gold"))
from reference import CORE, document, surfaces
from rescan import TARGETS
from seal_gold import check

# Explicit display subset. No arbitrary names, body surface, source headers or lab records.
SERIES = {"source": "sag", "cross": "cor", "ax3": "ax1", "ax4": "ax2", "ax5": "ax3"}


def encode(data):
    return base64.b64encode(data).decode("ascii")


def crop(card, center):
    lines = json.loads(gzip.decompress(base64.b64decode(card["lines"])))
    loops = [np.array(l).reshape(-1, 2) for k in CORE for l in lines.get(k, []) if len(l) >= 6]
    if not loops:
        return None
    points = np.vstack(loops)
    hull = points[ConvexHull(points).vertices]
    raw = Image.open(BytesIO(base64.b64decode(card["pic"]))).convert("L")
    # Only a tight spinal region. Mask everything outside the contour envelope
    # and exclude the margins where scanner annotations might otherwise remain.
    pad = 10
    mask = Image.new("L", raw.size)
    draw = ImageDraw.Draw(mask)
    polygon = [tuple(p) for p in hull]
    draw.polygon(polygon, fill=255)
    draw.line(polygon + polygon[:1], fill=255, width=pad * 2, joint="curve")
    border = np.ceil(np.array(raw.size) * 0.06).astype(int)
    x, y = np.maximum(border, np.floor(hull.min(axis=0)).astype(int) - pad)
    right, bottom = np.minimum(
        np.array(raw.size) - border, np.ceil(hull.max(axis=0)).astype(int) + pad + 1
    )
    if min(right - x, bottom - y) < 20:
        return None
    pixels = Image.new("L", raw.size)
    pixels.paste(raw, mask=mask)
    pixels = pixels.crop((x, y, right, bottom))
    matrix = np.array(card["matrix"], dtype=float)
    axes = matrix[:3, :2]
    start = matrix[:3, 3] + axes @ [x, y] - center
    return pixels, {
        "plane": SERIES[card["series"]],
        "origin": start.tolist(),
        "axes": axes.T.tolist(),
        "outline": [(l - [x, y]).round(2).ravel().tolist() for l in loops],
        "w": pixels.width,
        "h": pixels.height,
        "pixels": encode(pixels.tobytes()),
    }


def bundle(root, checker):
    info = check(root)
    if info["edition"] != "GOLD 03":
        raise ValueError("This publisher is for the reviewed GOLD 03 schema")
    models = surfaces(root / "gold.npz")
    points = np.vstack([models[k].points for k in CORE])
    center = (points.min(axis=0) + points.max(axis=0)) / 2
    parts = []
    for key in TARGETS:
        m = models[key]
        xyz = (m.points - center).astype("<f4")
        faces = m.triangles.astype("<u4")
        if (
            not np.isfinite(xyz).all()
            or faces.max() >= len(xyz)
            or not np.allclose(xyz.astype(float) + center, m.points, atol=0.0001, rtol=0)
        ):
            raise ValueError("Geometry mismatch")
        parts.append({"key": key, "xyz": encode(xyz.tobytes()), "faces": encode(faces.tobytes())})
    cards = []
    with TemporaryDirectory() as work:
        pending = {}
        for card in document(root / "browser-data.json")["cards"]:
            if card["series"] not in SERIES:
                continue
            result = crop(card, center)
            if result:
                pixels, entry = result
                path = Path(work) / f"{len(pending)}.png"
                pixels.save(path)
                pending[path] = entry
        if not pending:
            raise ValueError("Nothing to review")
        # The checker removes every candidate where either recognition pass finds text.
        subprocess.run([checker, work], check=True)
        for path, entry in pending.items():
            if path.exists():
                if Image.open(path).tobytes() != base64.b64decode(entry["pixels"]):
                    raise ValueError("Changed pixels")
                with Image.open(path) as original:
                    larger = original.resize((original.width * 2, original.height * 2))
                larger.save(path)
        subprocess.run([checker, work], check=True)
        cards = [entry for path, entry in pending.items() if path.exists()]
    if {c["plane"] for c in cards} != set(SERIES.values()):
        raise ValueError("A required view did not pass")
    return {"version": 1, "edition": info["edition"], "parts": parts, "cards": cards}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("checker", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    raw = json.dumps(
        bundle(args.root, args.checker), separators=(",", ":"), allow_nan=False
    ).encode()
    with args.output.open("xb") as out:
        out.write(gzip.compress(raw, compresslevel=6, mtime=0))
