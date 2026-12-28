"""Independent whole-disc intersections and slab components on the original MR cards."""

import base64
import json
import sys
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image
from scanner import DISCS, LEVELS, document, inputs, sealed

# isort: split
from reference import BONES, surfaces

from trasluz.core.hashing import write_sidecar
from trasluz.simulate.section import Plane, contours


def layers(whole, center):
    """Encode the simulation fields independently of displayed MR brightness."""
    if (
        whole.shape != center.shape
        or whole.dtype != np.uint16
        or center.dtype != np.uint16
        or np.any(center > whole)
    ):
        raise ValueError("Inconsistent disc weights")
    rim = whole - center
    w = np.rint(whole.astype(float) / 257).astype("u1")
    c = np.rint(center.astype(float) / 257).astype("u1")
    return np.stack([w, c, np.rint(rim.astype(float) / 257).astype("u1")], axis=-1)


def cuts(mesh, plane):
    rows = []
    for delta in (-0.25, 0, 0.25):
        height = delta * plane.thickness_mm / plane.interval_mm
        lines = contours(mesh, plane, height)
        rows.append([np.round(line, 3).tolist() for line in lines])
    return rows


def encode(field):
    f = BytesIO()
    Image.fromarray(field.swapaxes(0, 1)).save(f, format="PNG")
    return base64.b64encode(f.getvalue()).decode("ascii")


def build(out, destination):
    plan, guide, _ = inputs(out)
    results = document(out / "results.json")
    if (
        sealed(out / "geometry.json") != results["geometry"]
        or sealed(out / "world.npz") != document(out / "extracted.json")["world"]
    ):
        raise ValueError("Changed model")
    meshes = surfaces(out / "world.npz")
    cards = {(v["series"], v["slice"]): (i, v) for i, v in enumerate(guide["cards"], 1)}
    data = {
        "edition": plan.get("edition", "GOLD 02"),
        "levels": LEVELS,
        "series": {},
        "geometry": results["geometry"],
    }
    for key, row in plan["stacks"].items():
        series = results["series"][key]
        by_frame = []
        for j in range(row["shape"][2]):
            i, card = cards[key, j + 1]
            name = f"{key}-{j + 1}-mr.png"
            path = out / "images" / name
            if sealed(path) != series["frames"][str(j + 1)]["files"][name]:
                raise ValueError("Different original")
            with Image.open(path) as im:
                if list(im.size) != card["size"] or im.mode != "L":
                    raise ValueError("Unexpected grid")
            by_frame.append(
                {
                    "id": i,
                    "n": j + 1,
                    "image": base64.b64encode(path.read_bytes()).decode("ascii"),
                    "parts": {},
                }
            )
        for level, part in enumerate(DISCS):
            with np.load(out / "fractions" / (part + ".npz"), allow_pickle=False) as z:
                if key + "_start" not in z:
                    continue
                x, y, first = map(int, z[key + "_start"])
                field = layers(z[key + "_0"], z[key + "_1"])
            for k in range(field.shape[2]):
                pixel = field[:, :, k]
                if not pixel[:, :, 0].any():
                    continue
                j = k + first
                _, card = cards[key, j + 1]
                plane = Plane(
                    np.broadcast_to(np.uint8(0), card["size"]),
                    np.array(card["matrix"]),
                    row["thickness_mm"],
                )
                levels = by_frame[j]["parts"]
                levels[str(level)] = {
                    "origin": [x, y],
                    "map": encode(pixel),
                    "disc": cuts(meshes[part], plane),
                    "bone": [cuts(meshes[p], plane) for p in BONES[level : level + 2]],
                }
        data["series"][key] = by_frame
        print(key, len(by_frame), sum(len(f["parts"]) for f in by_frame), flush=True)
    with destination.open("x", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
    write_sidecar(destination)


def render(source, destination):
    data = document(source)
    page = Path(__file__).with_name("rim.html").read_text()
    if data.get("edition") == "GOLD 03":
        page = page.replace("GOLD 02", "GOLD 03")
    payload = json.dumps(data, allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")
    with destination.open("x", encoding="utf-8") as f:
        f.write(page.replace("/*DATA*/", payload))
    write_sidecar(destination)


if __name__ == "__main__":
    {"build": build, "render": render}[sys.argv[1]](*map(Path, sys.argv[2:]))
