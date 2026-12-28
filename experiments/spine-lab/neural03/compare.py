"""Assemble an offline viewer with exact guide intersections and the original registered planes."""

import sys
from pathlib import Path
from urllib.parse import quote

import numpy as np
from field import BONES, DISCS, LAB, document, sealed, surfaces

# isort: split
from pack02 import THREE, compressed, serial

from trasluz.core.hashing import write_sidecar
from trasluz.simulate.section import Plane, contours


def pack(old, out):
    report = document(out / "checked.json")
    if (
        not report["verified"]
        or report["hash"] != sealed(out / "neural.blend")
        or report["parent"] != sealed(old / "gold.blend")
        or report["audit"] != sealed(out / "audit.json")
        or document(out / "audit.json")["guides"] != sealed(out / "guides.json")
        or document(out / "guides.json")["geometry"] != sealed(out / "guides.npz")
        or document(old / "release.json")["files"]["browser-data.json"]
        != sealed(old / "browser-data.json")
        or sealed(old / "release.json") != sealed(out / "release.json")
    ):
        raise ValueError("Wrong display source")
    parent = document(old / "browser-data.json")
    guide = document(out / "guide.json")
    if parent["assembly"] != sealed(out / "gold.npz"):
        raise ValueError("Mismatched assembly")
    meshes = surfaces(out / "guides.npz")
    rec = document(out / "audit.json")["records"]
    lines = document(out / "guides.json")["records"]
    ref = {k: parent["ref"][k] for k in (*DISCS, *BONES, "spinal_canal", "spinal_cord")}
    for k, m in meshes.items():
        raw = m.points.astype("<f4").tobytes() + m.triangles.astype("<u4").tobytes()
        ref[k] = {
            "n": len(m.points),
            "f": len(m.triangles),
            "kind": "guide",
            "buf": compressed(raw),
        }
        rec[k]["path"] = np.round(lines[k]["path"], 4).tolist()
        rec[k]["start"] = lines[k]["exit_index"]
    cards = parent["cards"]
    reg = document(out / "registration.json")["stacks"]
    for c, a in zip(cards, guide["cards"], strict=True):
        if a["series"] != c["series"] or a["matrix"] != c["matrix"] or a["slice"] != c["s"]:
            raise ValueError("Plane index mismatch")
        plane = Plane(np.empty((1, 1)), np.array(c["matrix"]), reg[c["series"]]["thickness"])
        c["cuts"] = {}
        for k, m in meshes.items():
            paths = [loop.round(3).ravel().tolist() for loop in contours(m, plane)]
            if paths:
                c["cuts"][k] = paths
        c.pop("lines")
    for k, r in rec.items():
        for i in [n for pair in r["pairs"] for n in pair]:
            if k not in cards[i - 1]["cuts"]:
                raise ValueError("Missing plane intersection")
    dest = out / "viewer.json"
    with dest.open("x") as f:
        f.write(
            serial(
                {
                    "ref": ref,
                    "records": rec,
                    "cards": cards,
                    "discs": DISCS,
                    "bones": BONES,
                    "scene": report["hash"],
                }
            )
        )
    write_sidecar(dest)


def page(old, out):
    if (
        old.resolve().parent != out.resolve().parent
        or sealed(old / "release.json") != sealed(out / "release.json")
        or sealed(old / "index.html") != document(old / "release.json")["files"]["index.html"]
    ):
        raise ValueError("Expected the checked parent beside the derivative")
    sealed(out / "viewer.json")
    payload = (out / "viewer.json").read_text()
    if "</script" in payload.lower():
        raise ValueError("Unsafe payload")
    shifts = document(out / "shifts.json")
    if shifts["audit"] != sealed(out / "audit.json"):
        raise ValueError("Wrong sensitivity audit")
    stats = {}
    for k, rows in shifts["records"].items():
        controls = [r for r in rows if r["radius"] == 1.5]
        if len(controls) != 8:
            raise ValueError("Incomplete offsets")
        stats[k] = {
            str(i): sum(pair in r["retained"] for r in controls)
            for pair in rows[0]["retained"]
            for i in pair
        }
    html = Path(__file__).with_name("compare.html").read_text()
    code = Path(__file__).with_name("compare.js").read_text()
    modules = serial(
        [
            compressed((THREE / f).read_bytes())
            for f in ("three.core.js", "three.module.js", "addons/controls/OrbitControls.js")
        ]
    )
    html = (
        html.replace("%%PARENT%%", quote(old.resolve().name, safe=""))
        .replace("%%STATS%%", serial(stats))
        .replace("%%MODULES%%", modules)
        .replace("%%LICENSE%%", (THREE / "LICENSE").read_text())
        .replace(
            "%%SCRIPT%%",
            (LAB / "v7/viewer.js").read_text().split("  const meta=JSON.parse")[0] + code,
        )
    )
    return html.replace("%%DATA%%", payload)


def render(old, out):
    content = page(old, out)
    with (out / "index.html").open("x") as f:
        f.write(content)
    write_sidecar(out / "index.html")


if __name__ == "__main__":
    {"pack": pack, "render": render}[sys.argv[1]](*map(Path, sys.argv[2:]))
