"""Offline original slices, true mesh sections and a synchronised 3D comparison."""

import base64
import sys
from pathlib import Path

import numpy as np
from limits04 import Limits, segments
from refine04 import DISCS, document, sealed, surfaces

# isort: split
from field import BONES
from pack02 import THREE, compressed, serial

from trasluz.core.hashing import write_sidecar

HERE = Path(__file__).resolve().parent


def checked_parent(old, out, neural, scene="gold04.blend"):
    release = document(old / "release.json")["files"]
    report = document(out / "checked.json")
    planes = document(out / "planes.json")
    neural_meta = document(neural / "neural-release.json")
    if (
        not report["verified"]
        or report["hash"] != sealed(out / scene)
        or report["pack"] != sealed(out / "planes.json")
        or planes["gold"] != sealed(out / "gold.npz")
        or planes["local"] != sealed(out / "local.npz")
        or planes["parent"] != release["gold.blend"]
        or neural_meta["parent"] != sealed(old / "release.json")
        or neural_meta["files"]["viewer.json"] != sealed(neural / "viewer.json")
        or sealed(old / "cards.json") != release["cards.json"]
    ):
        raise ValueError("Unbound source")
    return planes, document(neural / "viewer.json"), report


def pack(old, out, neural, scene="gold04.blend", extend=None):
    planes, prior, report = checked_parent(old, out, neural, scene)
    geo = surfaces(out / "gold.npz")
    limits = Limits(
        document(out / "guide.json")["cards"], {k: (m.points, m.triangles) for k, m in geo.items()}
    )
    signals = surfaces(out / "local.npz")
    ref = {k: prior["ref"][k] for k in prior["records"]}
    ref["earlier"] = prior["ref"][DISCS[-1]]
    for k, m in {
        **{k: geo[k] for k in (*BONES, *DISCS, "spinal_canal", "spinal_cord")},
        **signals,
    }.items():
        ref[k] = {
            "n": len(m.points),
            "f": len(m.triangles),
            "buf": compressed(
                m.points.astype("<f4").tobytes() + m.triangles.astype("<u4").tobytes()
            ),
        }
        clip = limits.mask(k, m.points)
        if clip.any():
            ref[k]["limit"] = np.flatnonzero(clip).tolist()
    orig = document(old / "release.json")["files"]
    stacks = document(old / "registration.json")["stacks"]
    cards = []
    accepted = 0
    for c in document(old / "cards.json"):
        s = c["series"]
        k = c["file"]
        if Path(k).name != k or sealed(old / k) != orig[k]:
            raise ValueError("Changed source image")
        accepted += int(c["accepted"])
        row = {
            "stack": s,
            "s": c["slice"],
            "matrix": c["matrix"],
            "size": c["size"],
            "seq": stacks[s]["seq"],
            "axis": stacks[s]["orientation"],
            "i": accepted if c["accepted"] else 0,
            "pic": base64.b64encode((old / k).read_bytes()).decode(),
            "groups": {},
        }
        if c["accepted"]:
            cut = planes["sections"][accepted - 1]
            before = prior["cards"][accepted - 1]
            if (
                cut["series"] != s
                or cut["slice"] != c["slice"]
                or before["matrix"] != c["matrix"]
                or before["series"] != s
                or before["s"] != c["slice"]
            ):
                raise ValueError("Unmatched card")
            row["groups"] = {
                label: {
                    k: [np.round(np.asarray(p), 3).ravel().tolist() for p in ls]
                    for k, ls in parts.items()
                }
                for label, parts in cut["groups"].items()
            }
            M = np.asarray(c["matrix"])
            clipped = {}
            for parts in cut["groups"].values():
                for key, lines in parts.items():
                    if key not in geo:
                        continue
                    for line in lines:
                        xy = np.array(line)
                        pts = xy @ M[:3, :2].T + M[:3, 3]
                        for mask, run, closed in segments(xy, limits.mask(key, pts)):
                            if mask:
                                clipped.setdefault(key, []).append(
                                    (np.vstack([run, run[0]]) if closed else run)
                                    .round(3)
                                    .ravel()
                                    .tolist()
                                )
            if clipped:
                row["groups"]["Limit"] = clipped
            if before["cuts"]:
                row["groups"]["Guides"] = before["cuts"]
            if before["loops"] and "Marks" not in row["groups"]:
                row["groups"]["Marks"] = {"marks": before["loops"]}
        cards.append(row)
    if accepted != report["planes"]:
        raise ValueError("Coverage")
    data = {
        "ref": ref,
        "cards": cards,
        "before": list(prior["records"]),
        "signals": list(signals),
        "last": DISCS[-1],
        "bones": list(BONES),
        "discs": list(DISCS),
        "scene": report["hash"],
    }
    if extend is not None:
        extend(data, geo, limits)
    dst = out / "compare.json"
    with dst.open("x") as f:
        f.write(serial(data))
    write_sidecar(dst)


def page(out, customize=None):
    sealed(out / "compare.json")
    data = (out / "compare.json").read_text()
    if "</script" in data.lower():
        raise ValueError("Untrusted data")
    viewer = (HERE / "viewer04.js").read_text()
    loader = (HERE.parent / "v7/viewer.js").read_text().split("  const meta=JSON.parse")[0]
    modules = serial(
        [
            compressed((THREE / f).read_bytes())
            for f in ("three.core.js", "three.module.js", "addons/controls/OrbitControls.js")
        ]
    )
    template = (HERE / "viewer04.html").read_text()
    if customize is not None:
        template = customize(template)
    if (out / "review.html").is_file():
        template = template.replace('href="README.md"', 'href="review.html"')
    if all((out / (name + ".png")).is_file() for name in ("paths", "detail", "exits")):
        template = template.replace(
            "<!-- PREVIEWS -->",
            '<nav aria-label="Renders"><strong>Blender</strong> <a href="paths.png">Columna 3D</a> <a href="detail.png">Borde de L5–S1</a> <a href="exits.png">Corte axial</a></nav>',
        )
    return (
        template.replace("%%LICENSE%%", (THREE / "LICENSE").read_text())
        .replace("%%MODULES%%", modules)
        .replace("%%JS%%", loader + viewer)
        .replace("%%DATA%%", data)
    )


def render(out, customize=None):
    content = page(out, customize)
    with (out / "index.html").open("x") as f:
        f.write(content)
    write_sidecar(out / "index.html")


if __name__ == "__main__":
    {"pack": pack, "render": render}[sys.argv[1]](*map(Path, sys.argv[2:]))
