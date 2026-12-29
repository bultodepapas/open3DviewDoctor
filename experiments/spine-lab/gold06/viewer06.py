"""Offline paired review. Preserve the original face ordering, registered frames and images."""

import base64
import json
import sys
from pathlib import Path

import numpy as np
from evidence06 import LAB, document, registered, sealed, surfaces, write_sidecar
from scipy.ndimage import affine_transform

# isort: split
from viewer.pack import THREE, compressed

HERE = Path(__file__).resolve().parent
NAMES = {
    "sacrum": "Sacro",
    "spinal_canal": "Canal · aproximación",
    "spinal_cord": "Médula · parcial",
    "posterior_body_outline": "Piel posterior · lámina abierta",
    "posterior_subcutaneous_band": "Tejido subcutáneo · lámina abierta",
    "renal": "Riñón",
    "ilium": "Ilion",
    "gluteus_medius": "Glúteo medio",
    "gluteus_maximus": "Glúteo mayor",
}


def label(key, info):
    if key in NAMES:
        return NAMES[key]
    if key.startswith("vertebrae_"):
        return "Vértebra " + key.split("_")[-1]
    if key.startswith("intervertebral_disc_"):
        return "Disco " + "–".join(key.split("_")[-2:])
    if key[-2:] in ("_A", "_B"):
        return NAMES[key[:-2]] + " " + key[-1] + " · parcial"
    name = info["label"]
    return name[:1].upper() + name[1:]


def serial(x):
    return json.dumps(x, ensure_ascii=False, separators=(",", ":"), allow_nan=False).replace(
        "<", r"\u003c"
    )


def raster(mask, c):
    data, inv = mask
    m = inv @ np.asarray(c["matrix"])
    # Native zero-based pixel centres. Raster rows correspond to the second card coordinate.
    values = affine_transform(
        data,
        m[:3, [1, 0, 2]],
        offset=m[:3, 3],
        output_shape=(*c["size"][::-1], 1),
        order=0,
        output=np.uint8,
        prefilter=False,
    )
    return compressed(values.tobytes())


def pack(root, prior, previous, volumes, base, out):
    checked = document(out / "checked.json")
    audit = document(out / "audit.json")
    rep = document(out / "report.json")
    markers = document(out / "markers.json")
    guide = document(out / "guide.json")
    if (
        not checked["verified"]
        or checked["audit"] != sealed(out / "report.json")
        or checked["hash"] != sealed(out / "gold06.blend")
        or rep["planes"] != checked["pack"]
        or rep["geometry"] != markers["geometry"]
        or rep["geometry"] != sealed(out / "gold.npz")
        or rep["map"] != sealed(out / "map.npz")
        or audit["signals"] != sealed(out / "local.npz")
    ):
        raise ValueError("Unbound geometry or audit")
    views, masks, table = registered(root, volumes, base, previous)
    src = document(root / "release.json")["files"]
    if src["cards.json"] != sealed(root / "cards.json"):
        raise ValueError("Unexpected inventory")
    cards = []
    number = 0
    for c in document(root / "cards.json"):
        k = c["file"]
        if Path(k).name != k or sealed(root / k) != src[k]:
            raise ValueError("Changed reference")
        s = c["series"]
        if c["accepted"] != table[s]["accepted"]:
            raise ValueError("Registration mismatch")
        row = {
            "s": s,
            "n": c["slice"],
            "size": c["size"],
            "i": 0,
            "img": base64.b64encode((root / k).read_bytes()).decode("ascii"),
        }
        if c["accepted"]:
            ref = guide["cards"][number]
            number += 1
            if ref["file"] != k or ref["matrix"] != c["matrix"]:
                raise ValueError("Wrong frame")
            row.update(
                i=number,
                m=c["matrix"],
                pitch=views[s][3].tolist(),
                thickness=table[s]["thickness"],
                labels=[raster(masks[t], c) for t in ("native", "other")],
            )
        cards.append(row)
    if number != checked["planes"]:
        raise ValueError("Card count")
    print("verified cards", len(cards), flush=True)
    parts = {}
    with np.load(out / "map.npz", allow_pickle=False) as codes:
        for k, m in (surfaces(out / "gold.npz") | surfaces(out / "local.npz")).items():
            info = guide["parts"].get(k)
            meta = rep["results"][k]
            if len(codes[k]) != len(m.triangles) or len(codes[k]) != meta["faces"]:
                raise ValueError("Face mismatch")
            name = (
                label(k, info)
                if info
                else "Señal sin identificar · " + k.removeprefix("window_").replace("_", " / ")
            )
            parts[k] = {
                "title": name,
                "kind": info["kind"] if info else "signal",
                "origin": info["origin"] if info else "signal",
                "id": audit["label_ids"].get(k),
                "record": meta,
                "nv": len(m.points),
                "nf": len(m.triangles),
                "blob": compressed(
                    m.points.astype("<f4").tobytes()
                    + m.triangles.astype("<u4").tobytes()
                    + codes[k].tobytes()
                ),
            }
    previous_mesh = surfaces(out / "parent.npz")["sacrum"]
    payload = {
        "parts": parts,
        "cards": cards,
        "series": audit["series"],
        "palette": audit["palette"],
        "markers": markers["markers"],
        "focus": document(out / "inputs.json")["focus"],
        "prior": compressed(previous_mesh.points.astype("<f4").tobytes()),
        "scene": checked["hash"],
    }
    with (out / "payload.json").open("x") as f:
        f.write(serial(payload))
    write_sidecar(out / "payload.json")


def page(out):
    sealed(out / "payload.json")
    loader = (LAB / "v7/viewer.js").read_text().split("  const meta=JSON.parse")[0]
    modules = [
        compressed((THREE / name).read_bytes())
        for name in ("three.core.js", "three.module.js", "addons/controls/OrbitControls.js")
    ]
    content = (
        (HERE / "viewer06.html")
        .read_text()
        .replace("%%LICENSE%%", (THREE / "LICENSE").read_text())
        .replace("%%MODULES%%", serial(modules))
        .replace("%%JS%%", loader + (HERE / "viewer06.js").read_text())
        .split("%%DATA%%")
    )
    with (out / "index.html").open("x") as f:
        f.write(content[0])
        with (out / "payload.json").open() as stream:
            while block := stream.read(1024 * 1024):
                if "<" in block:
                    raise ValueError("Unexpected content")
                f.write(block)
        f.write(content[1])
    write_sidecar(out / "index.html")


if __name__ == "__main__":
    if sys.argv[1] == "page":
        page(Path(sys.argv[2]))
    else:
        pack(*map(Path, sys.argv[1:]))
