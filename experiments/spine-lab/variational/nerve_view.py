"""Write a self-contained offline comparison from a verified illustrative scene."""

import argparse
import base64
import io
import json
import os
from pathlib import Path

import nerve_local as local
import nerve_path
import numpy as np
from inputs import CORE, LAB, document, sealed
from PIL import Image
from reference import BONES, DISCS
from viewer.pack import THREE, compressed

from trasluz.core.coords import gltf_m_to_lps_mm
from trasluz.core.hashing import write_sidecar
from trasluz.core.structures import State, Tier
from trasluz.export import read_glb
from trasluz.mesh import TriangleMesh

HERE = Path(__file__).resolve().parent
COLOURS = {
    "bone": "#ebd7b7",
    "disc": "#31a1ab",
    "guide": "#ffae27",
    "muscle": "#c66251",
    "organ": "#b87fb5",
    "vessel": "#6d9bcf",
    "tendon": "#d1e0ee",
    "sheet": "#63c2c2",
    "cord": "#ffe78b",
}
GROUPS = {
    "muscle": "muscle",
    "organ": "organ",
    "bowel": "organ",
    "artery": "vessel",
    "vein": "vessel",
}


def geometry(mesh, group):
    raw = mesh.points.astype("<f4").tobytes() + mesh.triangles.astype("<u4").tobytes()
    return {"group": group, "n": len(mesh.points), "buf": compressed(raw)}


def image(view, hit, norm, span):
    """Crop native pixels without reslicing. Transpose u,v so u is horizontal."""
    vol = view.image
    pitch = np.asarray(vol.spacing[:2])
    uv = np.asarray(hit["uv"])
    low = np.maximum(0, np.floor(uv - span / pitch / 2)).astype(int)
    high = np.ceil(uv + span / pitch / 2).astype(int) + 1
    plane = vol.data[low[0] : high[0], low[1] : high[1], hit["slice"] - 1]
    buf = io.BytesIO()
    pixels = np.clip(plane.T.astype(float) * (255 / norm), 0, 255).astype(np.uint8)
    Image.fromarray(pixels).save(buf, format="PNG")
    return {
        "pic": base64.b64encode(buf.getvalue()).decode("ascii"),
        "pitch": pitch.tolist(),
        "uv": (uv - low + 0.5).tolist(),
        "xyz": hit["xyz"],
        "slice": hit["slice"],
    }


def samples(review, line, record, *, span=32):
    """Use the exact displayed crossing, including segment index for repeated hits."""
    if not record["displayed"] or record["reason"] not in ("prior", "refined"):
        raise ValueError("No displayed route")
    if record["reason"] == "refined" and not local.preserves(record["before"], record["after"]):
        raise ValueError("Lost paired support")
    row = record["before" if record["reason"] == "prior" else "after"]
    pairs = nerve_path.matches(row["hits"])
    if not pairs or record["pairs"] != pairs or row["pairs"] != pairs:
        raise ValueError("Mismatched pair set")
    by_key = {(h["card"], h["index"]): h for h in row["hits"]}
    actual = {(h["card"], h["index"]): h for k in ("t1", "source") for h in review.audit(k, line)}
    if len(by_key) != len(row["hits"]) or any(actual.get(k) != h for k, h in by_key.items()):
        raise ValueError("Crossing disagrees with the exported curve or source")
    result = []
    for a, b, i, j in sorted(pairs, key=lambda pair: pair[2]):
        result.append(
            [
                image(review.views[k][0], by_key[key], review.norm[k], span)
                for k, key in (("t1", (a, i)), ("source", (b, j)))
            ]
        )
    return result


def payload(gold, volumes, out):
    local.verify(out)
    audit = document(out / "audit.json")
    if (
        sealed(gold / "release.json") != audit["reference"]
        or sealed(gold / "parent.json") != audit["manifest"]
        or audit["sources"] != {k: sealed(volumes / (k + ".nii.gz")) for k in local.field.SERIES}
    ):
        raise ValueError("Changed source")
    local.check(gold)
    review = local.routes.Review(gold, volumes)
    nodes, meta = read_glb(out / "model.glb")
    groups = {k: "bone" for k in BONES} | {k: "disc" for k in DISCS}
    groups.update({k: GROUPS[v["kind"]] for k, v in audit["context"]["accepted"].items()})
    selected = {k: v for k, v in audit["curves"].items() if v["displayed"]}
    if (
        nodes.keys() != groups.keys() | selected.keys()
        or groups.keys() & selected.keys()
        or not set(CORE) <= groups.keys()
        or meta["measured"] is not False
        or meta["illustration"] is not True
        or meta["source_sha256"] != audit["sources"]["source"]
    ):
        raise ValueError("Incompatible illustration")
    parts, paths = {}, {}
    for key, node in nodes.items():
        if node.extras["tier"] != Tier.D.value or node.extras["state"] != State.CARE.value:
            raise ValueError("Unexpected fidelity mark")
        mesh = TriangleMesh(gltf_m_to_lps_mm(node.points), node.triangles)
        if key in selected:
            record = selected[key]
            line = mesh.points[:-2].reshape(97, local.SIDES, 3).mean(1)
            paths[key] = {"pairs": samples(review, line, record), "status": record["reason"]}
        parts[key] = geometry(mesh, groups.get(key, "guide"))
    return {"synthetic": False, "parts": parts, "paths": paths}


def render(data):
    template = (HERE / "nerve_view.html.in").read_text()
    files = ("three.core.js", "three.module.js", "addons/controls/OrbitControls.js")
    modules = [compressed((THREE / f).read_bytes()) for f in files]
    loader, sep, _ = (LAB / "v7/viewer.js").read_text().partition("  const meta=JSON.parse")
    if not sep:
        raise ValueError("Offline loader changed")
    script = loader + (HERE / "nerve_view.js").read_text()
    return (
        template.replace("%%TOKENS%%", (LAB.parents[1] / "design/tokens.css").read_text())
        .replace("%%LICENSE%%", (THREE / "LICENSE").read_text())
        .replace("%%MODULES%%", json.dumps(modules))
        .replace("%%SCRIPT%%", script)
        .replace(
            "%%DATA%%",
            json.dumps(
                {**data, "colours": COLOURS}, allow_nan=False, separators=(",", ":")
            ).replace("<", r"\u003c"),
        )
    )


def build(gold, volumes, out):
    html = render(payload(gold, volumes, out))
    path = out / "index.html"
    with path.open("x") as f:
        f.write(html)
    write_sidecar(path)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("gold", "volumes", "out"):
        parser.add_argument(name, type=Path)
    build(**vars(parser.parse_args()))
