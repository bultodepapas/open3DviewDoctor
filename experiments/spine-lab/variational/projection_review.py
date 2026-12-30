"""Attach conditional projection checks to a copy of the two sealed illustrations."""

import argparse
import base64
import gzip
import io
import os
from pathlib import Path

import nerve_local
import nerve_view
import numpy as np
import profile_review
import projection24 as model
from assess import private_output
from inputs import document, sealed
from PIL import Image
from reference import put

from trasluz.core.hashing import sha256_file, write_sidecar

HERE = Path(__file__).resolve().parent


def pixels(hit):
    raw = base64.b64decode(hit["pic"], validate=True)
    with Image.open(io.BytesIO(raw), formats=["PNG"]) as f:
        return np.array(f)


def line_of(part):
    if part["group"] != "guide" or part["n"] != 97 * nerve_local.SIDES + 2:
        raise ValueError("Unexpected guide topology")
    buf = gzip.decompress(base64.b64decode(part["buf"], validate=True))
    vertices = np.frombuffer(buf, dtype="<f4", count=part["n"] * 3).astype(float)
    return vertices[:-6].reshape(97, nerve_local.SIDES, 3).mean(1)


def crossing(plane, hit, point, line, segment):
    # Bind the exact float32 viewer line to the registered centre of this pixel.
    if not 0 <= segment < len(line) - 1:
        raise ValueError("Invalid segment")
    p = np.asarray(point["xyz"])
    a, b = line[segment : segment + 2]
    v = b - a
    if not np.isfinite(v).all() or v @ v <= 1e-12:
        raise ValueError("Degenerate guide")
    f = np.clip((p - a) @ v / (v @ v), 0, 1)
    if not np.linalg.norm(p - (a + v * f)) < 1e-4:
        raise ValueError("Point off curve")
    matrix, thickness = plane
    pitch = np.linalg.norm(matrix[:3, :3], axis=0)
    if not np.all(pitch > 0) or not np.allclose(pitch[:2], hit["pitch"], atol=1e-5, rtol=0):
        raise ValueError("Pixel spacing mismatch")
    anchor = matrix @ np.array([*point["uv"], 0, 1])
    shift = np.array(point["uv"]) + 0.5 - hit["uv"]
    if (
        not np.allclose(anchor, [*p, 1], atol=1e-5, rtol=0)
        or not np.array_equal(
            np.rint(shift), np.maximum(0, np.floor(np.array(point["uv"]) - 16 / pitch[:2]))
        )
        or not np.allclose(shift, np.rint(shift), atol=1e-5, rtol=0)
    ):
        raise ValueError("Crop centre mismatch")
    return model.Plane(
        pixels(hit), np.asarray(hit["uv"]), pitch[:2], (matrix[:3, :3] / pitch).T, thickness
    )


def registration(gold, audit):
    private_output(gold)
    if (
        sealed(gold / "release.json") != audit["reference"]
        or sealed(gold / "parent.json") != audit["manifest"]
    ):
        raise ValueError("Unmatched study frame")
    receipt = document(gold / "parent.json")
    for key in ("registration.json", "cards.json"):
        if sealed(gold / key) != receipt["files"][key]:
            raise ValueError("Unbound plane metadata")
    stacks = document(gold / "registration.json")["stacks"]
    result = {}
    for card in document(gold / "cards.json"):
        k = card["series"]
        if k not in ("t1", "source") or not card["accepted"]:
            continue
        row = stacks[k]
        key = (k, card["slice"])
        if key in result or not row["accepted"] or row["hash"] != audit["sources"][k]:
            raise ValueError("Unverified plane")
        result[key] = (np.array(card["matrix"]), float(row["thickness"]))
    return result


def encoded(array):
    stream = io.BytesIO()
    Image.fromarray(array).save(stream, format="PNG")
    return base64.b64encode(stream.getvalue()).decode()


def images(plane, fit):
    if fit is None:
        return None
    # Only pixels with out-of-fold predictions are displayed in these windows.
    pred = np.zeros_like(plane.pixels)
    error = np.zeros_like(pred)
    pred[fit.region] = np.rint(np.clip(fit.prediction, 0, 1) * 255).astype("u1")
    residual = np.abs(plane.pixels[fit.region] / 255 - fit.prediction)
    error[fit.region] = np.rint(255 * np.minimum(1, 4 * residual)).astype("u1")
    return {"prediction": encoded(pred), "residual": encoded(error)}


def consecutive(pairs):
    if len(pairs) != 3:
        return False
    steps = np.diff([[hit["slice"] for hit in pair] for pair in pairs], axis=0)
    return bool(np.all(abs(steps) == 1) and np.array_equal(steps[0], steps[1]))


def decorate(row, measurements):
    rows = []
    for pair, (planes, tangent) in zip(row["pairs"], measurements, strict=True):
        status, fits = (
            model.evaluate(planes, tangent) if tangent is not None else ("unresolved", [None, None])
        )
        rows.append((tangent, status, fits))
        for item, plane, fit in zip(pair, planes, fits, strict=True):
            item["check"] = images(plane, fit)
    states = []
    for i in range(len(rows)):
        if 0 < i < len(rows) - 1 and consecutive(row["pairs"][i - 1 : i + 2]):
            states.append(model.consensus(rows[i - 1 : i + 2], 1))
        else:
            states.append(model.consensus([rows[i]], 0))
    row["projections"] = states


def tangent(line, indices):
    vectors = np.asarray([line[min(96, i + 3)] - line[max(0, i - 2)] for i in indices])
    lengths = np.linalg.norm(vectors, axis=1)
    if not np.all(lengths > 1e-6):
        raise ValueError("Undefined path tangent")
    vectors /= lengths[:, None]
    if vectors[0] @ vectors[1] < np.cos(np.pi / 6):
        return None
    return vectors.mean(0)


def measured(row, line, record, frames):
    hits = record["before" if record["reason"] == "prior" else "after"]["hits"]
    lookup = {(h["card"], h["index"]): h for h in hits}
    matches = sorted(record["pairs"], key=lambda p: p[2])
    for pair, (a, b, i, j) in zip(row["pairs"], matches, strict=True):
        planes = []
        for hit, key in zip(pair, ((a, i), (b, j)), strict=True):
            point = lookup[key]
            plane = frames[point["series"], point["slice"]]
            planes.append(crossing(plane, hit, point, line, key[1]))
        yield planes, tangent(line, [i, j])


def build(gold, parent, cord, out):
    private_output(out)
    if out.exists():
        raise FileExistsError("Choose a new private output folder")
    data, receipt = profile_review.bind(parent, cord)
    audit = document(parent / "audit.json")
    frames = registration(gold, audit)
    for k, row in data["paths"].items():
        line = line_of(data["parts"][k])
        decorate(row, measured(row, line, audit["curves"][k], frames))
    content = nerve_view.render(profile_review.patterns(data))
    copy = profile_review.unpack(content)
    if copy["parts"] != data["parts"] or copy["paths"] != data["paths"]:
        raise ValueError("Unverified viewer")
    out.mkdir(mode=0o700)
    path = out / "index.html"
    with path.open("x") as f:
        f.write(content)
    receipt.update(
        view=write_sidecar(path),
        illustration=True,
        geometry_changed=False,
        manifest=audit["manifest"],
        reference=audit["reference"],
        code={
            n: sha256_file(HERE / n)
            for n in (
                "projection24.py",
                "projection_review.py",
                "profile23.py",
                "profile_review.py",
                "nerve_view.html.in",
                "nerve_view.py",
                "nerve_view.js",
            )
        },
    )
    put(out / "receipt.json", receipt)
    if document(out / "receipt.json")["view"] != sealed(path):
        raise ValueError("Output hash mismatch")


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("gold", "parent", "cord", "out"):
        parser.add_argument(key, type=Path)
    build(**vars(parser.parse_args()))
