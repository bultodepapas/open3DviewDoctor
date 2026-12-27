"""Offline slice comparison from Blender, calibrated with other planes of the same stack."""

import base64
import io
import json
import sys
from pathlib import Path

import numpy as np
from forward import project
from PIL import Image
from refine import registered
from review.pack import encode_image, letters
from scipy import ndimage as nd
from surface import read

from trasluz.core.hashing import verify_sidecar, write_sidecar


def family(key):
    if key.startswith("vertebrae_") or key == "sacrum":
        return "bone"
    if key.startswith("intervertebral_disc_"):
        return "disc"
    return key


def fractions(parts, vol, matrix, width):
    # Quantisation to one byte per class only affects this grey preview.
    maps = {}
    for key, m in parts.items():
        tissue = family(key)
        projected = project(m, vol, matrix, width, sigma_mm=float(np.mean(vol.spacing[:2])))
        a = maps.setdefault(tissue, np.zeros(vol.shape, dtype="u1"))
        np.add(a, np.rint(projected * 255).astype("u2"), out=projected)
        np.minimum(projected, 255, out=a, casting="unsafe")
    return maps


def other_medians(x, maps):
    palette = {}
    for name, mass in maps.items():
        # Per-plane medians, excluding the plane to be predicted.
        measures = []
        for k in range(x.shape[2]):
            pixels = x[:, :, k][mass[:, :, k] > 210]
            measures.append(float(np.median(pixels)) if pixels.size >= 25 else None)
        palette[name] = []
        for k in range(x.shape[2]):
            other = [value for i, value in enumerate(measures) if i != k and value is not None]
            palette[name].append(float(np.median(other)) if other else None)
    return palette


def png(array):
    stream = io.BytesIO()
    Image.fromarray(np.swapaxes(array, 0, 1)).save(stream, "PNG", compress_level=3)
    return base64.b64encode(stream.getvalue()).decode("ascii")


def synth(maps, palette, k, low, high):
    reference = next(iter(maps.values()))
    intensity = np.zeros(reference.shape[:2], "f")
    support = np.zeros_like(intensity)
    boundary = np.zeros_like(intensity, dtype=bool)
    for key, mask in maps.items():
        prob = mask[:, :, k].astype("f") / 255
        value = palette[key][k]
        if value is not None:
            intensity += prob * value
            support += prob
        interior = prob >= 0.5
        boundary |= interior & ~nd.binary_erosion(interior)
    # Black outside modelled support. Blending with black is for display only.
    prediction = intensity / np.maximum(support, 1e-6)
    grey = np.clip((prediction - low) * 255 / (high - low), 0, 255) * support.clip(0, 1)
    return grey.astype("u1"), prediction, boundary, support


def compare(volume, maps, limits, palette, k):
    low, high = limits
    orig = volume.data[:, :, k]
    pair = [synth(m, palette, k, low, high) for m in maps]
    valid = (pair[0][3] > 0.55) & (pair[1][3] > 0.55)
    band = nd.distance_transform_edt(~(pair[0][2] | pair[1][2]), sampling=volume.spacing[:2]) <= 1.5
    valid &= band
    item = {"index": k + 1, "original": encode_image(orig, low, high)}
    stats = {"pixels": int(valid.sum())}
    for idx, (grey, prediction, border, _) in enumerate(pair):
        label = ["Prior", "Final"][idx]
        item[label.lower()] = png(grey)
        edges = np.zeros((*border.shape, 4), "u1")
        edges[border] = [224, 157, 253, 245] if not idx else [75, 246, 211, 245]
        item["outline" + label] = png(edges)
        error = np.abs(orig[valid] - prediction[valid]) / (high - low)
        stats[label] = float(error.mean()) if error.size else None
        color = np.zeros((*grey.shape, 3), "u1")
        for j, (a, b) in enumerate(zip((101, 234, 217), (255, 203, 125), strict=True)):
            color[:, :, j][valid] = np.interp(error, [0, 0.08, 0.25], [0, a, b]).astype("u1")
        item["error" + label] = png(color)
    return item, stats


def pack(base, out):
    for name in ["previous.npz", "blender4.npz", "acquisition.json"]:
        verify_sidecar(out / name)
    stacks = []
    evidence = {}
    prior, final = [read(out / name) for name in ("previous.npz", "blender4.npz")]
    if prior.keys() != final.keys():
        raise ValueError("Only common tissue classes are comparable")
    info = json.loads((out / "acquisition.json").read_text())
    names = {
        "source": "Sagital T2",
        "cross": "Coronal T2",
        "stir": "Sagital STIR",
        "t1": "Sagital T1",
    }
    names.update({key: "Axial T2 · " + key[2:] for key in sorted(info) if key.startswith("ax")})
    for name, vol, matrix in registered(base, names):
        width = info[name]["thickness_mm"]
        maps = [fractions(model, vol, matrix, width) for model in (prior, final)]
        palette = other_medians(vol.data, maps[0])
        limits = np.percentile(vol.data, [0.05, 99.98])
        scans = []
        rows = []
        for k in range(vol.shape[2]):
            item, row = compare(vol, maps, limits, palette, k)
            scans.append(item)
            rows.append(row)
        u, v = vol.direction[:, :2].T
        stacks.append(
            {
                "title": names[name],
                "width": vol.shape[0],
                "height": vol.shape[1],
                "aspect": vol.spacing[1] / vol.spacing[0],
                "sides": [letters(t) for t in (-u, u, -v, v)],
                "scans": scans,
            }
        )
        scores = {
            k: float(
                np.average(
                    [r[k] for r in rows if r["pixels"]],
                    weights=[r["pixels"] for r in rows if r["pixels"]],
                )
            )
            for k in ["Prior", "Final"]
        }
        evidence[name] = {
            "palette": palette,
            "limits": limits.tolist(),
            "slices": rows,
            "mae": scores,
        }
        print(name, scores, flush=True)
        del maps
    here = Path(__file__).resolve().parent
    html = (
        (here / "projection.html")
        .read_text()
        .replace("/*TOKENS*/", (here.parents[2] / "design/tokens.css").read_text())
    )
    html = html.replace("/*APP*/", (here / "projection.js").read_text())
    html = html.replace(
        "<!--PAYLOAD-->",
        json.dumps(stacks, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c"),
    )
    (out / "proyeccion.html").write_text(html)
    write_sidecar(out / "proyeccion.html")
    (out / "projection.json").write_text(json.dumps(evidence, indent=2, allow_nan=False))


if __name__ == "__main__":
    pack(*map(Path, sys.argv[1:]))
