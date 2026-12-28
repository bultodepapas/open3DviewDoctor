"""Bind the two independent section engines, the frozen review and a checked 3D export."""

import json
import sys
from pathlib import Path

import numpy as np

LAB = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(LAB), str(LAB / "v4"), str(LAB / "v6")]

from anatomy import identify
from review_agent import coverage
from soft import NAMES
from trial import read, save, verified, verify_sidecar, write, write_sidecar
from viewer.pack import THREE, compressed

HERE = Path(__file__).resolve().parent


def check(out):
    choice = verified(out / "selection.json")
    digest = verify_sidecar(out / "v7.npz")
    chosen = choice["chosen_for_review"]
    before = verified(out / "preflight.json")
    if (
        digest != choice["inputs"][chosen]
        or digest != before["inputs"][chosen]
        or not before["contacts"][chosen]["passed"]
        or not verified(out / "quality.json")["results"][chosen]["safe"]
    ):
        raise ValueError("Unverified candidate")
    if verify_sidecar(out / "v5.npz") != choice["inputs"]["v5"]:
        raise ValueError("Unexpected baseline")
    return digest


def combine(out):
    digest = check(out)
    layers = read(out / "layered.npz")
    previous = read(out / "v5.npz")
    model = read(out / "v7.npz")
    verify_sidecar(out / "layered.npz")
    for name, m in previous.items():
        if (
            not np.array_equal(layers[name].triangles, m.triangles)
            or np.max(abs(layers[name].points - m.points)) > 1e-4
        ):
            raise ValueError("Layered scene has different baseline")
    combined = save(out / "combined.npz", {**layers, **model})
    # The V4 exporter verifies contacts against the combined assembly, not only the core.
    flight = verified(out / "preflight.json")
    result = flight["contacts"][verified(out / "selection.json")["chosen_for_review"]]
    write(
        out / "inspection_all.json",
        {
            "digest": combined,
            "self_contacts": result["self"],
            "intersections": result["between"],
            "core": digest,
        },
    )


def point_to_show(parts, fields, planes):
    # Pick a point by geometric change and field only. No reserve image intensity is queried.
    options = []
    for key in parts:
        if not key.startswith("vertebrae_"):
            continue
        d = fields[key + "__motion"]
        for i in np.argsort(-d)[:150]:
            if d[i] > 0:
                options.append((float(d[i]), key, int(i)))
    if not options:
        raise ValueError("No experimental movement")
    for _, key, i in sorted(options, reverse=True):
        loc = coverage(planes, parts[key].points[i])
        if all(
            loc.get(view, {}).get("status") == "covered"
            for view in ("source", "axial", "cross", "stir")
        ):
            return key, i
    _, key, i = max(options)
    return key, i


def pack(out):
    digest = check(out)
    payload = {}
    for tag in ["images", "legacy", "display", "v5", "v7"]:
        report = verified(out / (tag + "_planes.json"))
        path = out / (tag + ".pack")
        if report["planes"] != verify_sidecar(out / "planes.json") or report[
            "packed"
        ] != verify_sidecar(path):
            raise ValueError("Unmatched slice overlays")
        if tag != "images" and report["model"] != verify_sidecar(out / (tag + ".npz")):
            raise ValueError("Stale outlines")
        payload[tag] = path.read_text()
    if verified(out / "inspection_all.json")["digest"] != verify_sidecar(out / "combined.npz"):
        raise ValueError("Layered mesh was modified")
    meshes = read(out / "combined.npz")
    region = verified(out / "regions.json")
    support = verified(out / "support.json")
    if (
        region["v7"] != digest
        or region["fields"] != verify_sidecar(out / "regions.npz")
        or support["model_sha256"] != digest
        or support["support_sha256"] != verify_sidecar(out / "support.npz")
    ):
        raise ValueError("Stale vertex annotation")
    evidence = np.load(out / "support.npz", allow_pickle=False)
    fields = dict(np.load(out / "regions.npz", allow_pickle=False))
    parts = []
    for key, m in meshes.items():
        _, _, kind = identify(key)
        name = (
            (NAMES[int(key.split("_")[1])] + " · " + key.split("_")[0])
            if key.startswith("ax")
            else key
        )
        name = (
            name.replace("vertebrae_", "Vertebra ")
            .replace("intervertebral_disc_", "Disc ")
            .replace("_", " ")
        )
        n = len(m.points)
        raw = (
            m.points.astype("<f4").tobytes()
            + np.diff(m.triangles.astype("<i4").ravel(), prepend=np.int32(0))
            .astype("<i4")
            .tobytes()
        )
        raw += fields.get(key + "__motion", np.zeros(n)).astype("<f4").tobytes()
        raw += evidence.get(key, np.full(n, 4)).astype("u1").tobytes()
        parts.append(
            {
                "key": key,
                "label": name[0].upper() + name[1:],
                "kind": kind,
                "n": n,
                "m": len(m.triangles),
                "data": compressed(raw),
                "peaks": region["parts"].get(key, {}),
            }
        )
    focus = point_to_show(meshes, fields, verified(out / "planes.json"))
    meta = {
        "parts": parts,
        "focus": focus,
        "recipe": verified(out / "selection.json")["chosen_for_review"],
        "decision": verified(out / "validation.json")["decision"],
    }
    html = (HERE / "viewer.html").read_text()
    html = html.replace("<!--LICENSE-->", "<!--\n" + (THREE / "LICENSE").read_text() + "\n-->")
    modules = [
        compressed((THREE / f).read_bytes())
        for f in ("three.core.js", "three.module.js", "addons/controls/OrbitControls.js")
    ]
    html = html.replace("/*MODULES*/", json.dumps(modules)).replace(
        "/*PROGRAM*/", (HERE / "viewer.js").read_text()
    )
    html = html.replace(
        "<!--MODELS-->", json.dumps(meta, separators=(",", ":")).replace("<", r"\u003c")
    )
    for key, value in payload.items():
        html = html.replace("<!--" + key + "-->", value)
    path = out / "viewer.html"
    path.write_text(html)
    write_sidecar(path)
    print("Review viewer", len(parts), focus, flush=True)


if __name__ == "__main__":
    {"combine": combine, "pack": pack}[sys.argv[1]](Path(sys.argv[2]))
