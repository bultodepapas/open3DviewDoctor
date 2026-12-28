"""Prepare a local two-model comparison from bound exports and their actual MR sections."""

import argparse
import base64
import gzip
import json
import os
import re
from pathlib import Path

import numpy as np
from controls import CODES, HERE, PRIOR
from evaluate import bound
from export16 import reopen
from feedback import training
from pack15 import THREE, buffers, compressed
from produce import read
from score16 import NEW, held_out
from session import image_at, inputs

from trasluz.core.hashing import verify_sidecar, write_sidecar
from trasluz.simulate.section import Plane, contours


def cohort(name, i, count, shown, common):
    if (name, i) in shown:
        return "Vista del agente"
    if not held_out(name, i, count):
        return "Contexto"
    if (name, i) not in common:
        return "Fuera de la media"
    return "Prueba nueva" if name in NEW else "Prueba anterior"


def rectangle(plane, meshes, pad):
    xy = plane.to_plane(np.vstack([m.points for m in meshes]))[:, :2]
    return [*np.round(xy.min(axis=0) - pad, 2), *np.round(np.ptp(xy, axis=0) + 2 * pad, 2)]


def cuts(base, groups, scores):
    cards = inputs(base)
    stacks = read(base / "registration.json")["stacks"]
    shown = set(training(cards))
    common = {
        (key.split("/")[1], int(key.split("/")[2]))
        for k in (*NEW, "sag", "ax")
        for key in scores[k]["common"]
    }
    frames = {}
    for (name, i), card in cards.items():
        meta = stacks[name]
        phase = cohort(name, i, meta["planes"], shown, common)
        p = Plane(np.zeros((1, 1)), np.asarray(card["matrix"]), meta["thickness"])
        if name not in frames:
            ref = groups["A"]
            frames[name] = [
                rectangle(p, ref.values(), 34),
                *[rectangle(p, [ref[f"disc_{k}"]], 36) for k in range(1, 7)],
            ]
        with image_at(base, cards, name, i) as photo:
            if list(photo.size) != card["size"]:
                raise ValueError("Check input size")
        paths = {}
        for c, parts in groups.items():
            lines = {}
            for key, m in parts.items():
                lines_here = [xy.round(2).ravel().tolist() for xy in contours(m, p)]
                if lines_here:
                    lines[key] = lines_here
            paths[c] = lines
        yield {
            "name": name,
            "i": i,
            "phase": phase,
            "lines": paths,
            "view": frames[name],
            "frame": p.to_mm[:3, :].tolist(),
            "aspect": float(p.pitch[1] / p.pitch[0]),
            "image": base64.b64encode((base / card["file"]).read_bytes()).decode("ascii"),
        }


def confirm(base, previous, root):
    verify_sidecar(root / "scores.json")
    scores = read(root / "scores.json")
    if (
        verify_sidecar(base / "manifest.json") != scores["reference"]
        or verify_sidecar(previous / "scores.json") != scores["v15"]
        or any(verify_sidecar(root / c / "edition.json") != scores["editions"][c] for c in CODES)
    ):
        raise ValueError("Scores no longer match")
    return scores


def make(base, previous, root):
    scores = confirm(base, previous, root)
    old = bound(previous, base)
    groups = {c: old[c] for c in PRIOR} | reopen(base, previous, root)
    data = {
        "models": {c: {k: buffers(m) for k, m in parts.items()} for c, parts in groups.items()},
        "images": list(cuts(base, groups, scores)),
        "metrics": {k: scores[k] for k in (*NEW, "summary", "sag", "ax", "dice")},
        "score_id": verify_sidecar(root / "scores.json"),
    }
    (root / "payload.gz").write_bytes(
        gzip.compress(
            json.dumps(data, allow_nan=False, separators=(",", ":")).encode(),
            compresslevel=3,
            mtime=0,
        )
    )
    write_sidecar(root / "payload.gz")
    print(len(groups), "stages,", len(data["images"]), "sections")


def render(base, previous, root):
    confirm(base, previous, root)
    verify_sidecar(root / "payload.gz")
    source = (root / "payload.gz").read_bytes()
    if json.loads(gzip.decompress(source))["score_id"] != verify_sidecar(root / "scores.json"):
        raise ValueError("Repack after scoring")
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
        "DATA": base64.b64encode(source).decode("ascii"),
    }
    out = root / "index.html"
    page = re.sub("%%([A-Z]+)%%", lambda m: data[m[1]], (HERE / "compare16.html").read_text())
    out.write_text(page)
    write_sidecar(out)


if __name__ == "__main__":
    os.umask(0o077)
    p = argparse.ArgumentParser()
    for key in ("base", "previous", "root"):
        p.add_argument(key, type=Path)
    p.add_argument("--html-only", action="store_true")
    args = p.parse_args()
    if not args.html_only:
        make(args.base, args.previous, args.root)
    render(args.base, args.previous, args.root)
