"""Compare fixed mesh sections with edges on the actual acquisition planes.

Run with BASE OUTDIR as in sections.py. Distances describe image contrast, not
anatomical error. Sampling, smoothing and differentiation never mix slices.
"""

import json
import re
import sys
from pathlib import Path

import numpy as np
from scipy import ndimage as nd
from surface import read, transform

from trasluz.core.hashing import sha256_file
from trasluz.core.volume import Volume, load_nifti

MODELS = ("reference", "previous", "final")
STEP_MM = 0.25
SIGMA_MM = 0.45
WINDOW_MM = 2.5
TOLERANCE_MM = 0.5
CONTROL_MM = 1.5
MIN_LENGTH_MM = 10.0
PROFILE_MM = np.arange(-17, 18) * STEP_MM  # includes neighbours for subpixel peak estimation


def _segments(xyz, faces, k):
    """Indexed coordinates of triangle-plane crossings. Own ties on one side only."""
    z = xyz[:, 2] - k
    high = z[faces] > 0
    keep = high.any(1) & ~high.all(1)
    flags = high[keep]
    active = faces[keep]
    points = []
    for side in (True, False):
        i, j = np.where((flags == side) & (np.roll(flags, -1, axis=1) != side))
        a, b = active[i, j], active[i, (j + 1) % 3]
        t = z[a] / (z[a] - z[b])
        points.append(xyz[a, :2] + t[:, None] * (xyz[b, :2] - xyz[a, :2]))
    a, b = points
    # Two triangles can touch the plane along the same edge.
    if len(a) and np.any(z == 0):
        swap = (a[:, 0] > b[:, 0]) | ((a[:, 0] == b[:, 0]) & (a[:, 1] > b[:, 1]))
        a[swap], b[swap] = b[swap], a[swap]
        _, unique = np.unique(np.round(np.column_stack((a, b)), 9), axis=0, return_index=True)
        a, b = a[unique], b[unique]
    return a, b


def _sample(a, b, spacing):
    """Midpoint quadrature. A segment contributes its length, irrespective of tessellation."""
    delta = (b - a) * spacing
    length = np.linalg.norm(delta, axis=1)
    good = length > 1e-8
    delta, length = delta[good], length[good]
    count = np.ceil(length / STEP_MM).astype(int)
    seg = np.repeat(np.arange(len(count)), count)
    offset = np.arange(len(seg)) - (np.cumsum(count) - count)[seg] + 0.5
    uv = a[good][seg] + offset[:, None] / count[seg, None] * delta[seg] / spacing
    normal = delta[seg, ::-1] * [-1, 1] / length[seg, None]
    weights = length[seg] / count[seg]
    return uv, normal, weights


def _gradient(frame, spacing):
    """A slice-dependent scale shared by all models, including the displaced controls."""
    frame = frame.astype(np.float32)
    grad = np.stack(
        [
            nd.gaussian_filter(frame, SIGMA_MM / spacing, order=order) / spacing[i]
            for i, order in enumerate(((1, 0), (0, 1)))
        ]
    )
    p75, p99 = np.percentile(np.hypot(*grad), [75, 99])
    return grad, max(p75, 0.15 * p99)


def _peak(response, shift, threshold):
    """Strongest in-window local maximum. Distances are unsigned and in mm."""
    left, center, right = response[:, :-2], response[:, 1:-1], response[:, 2:]
    local = (center >= left) & (center >= right) & (center > threshold)
    # Estimate a sub-step position using a parabola through the three gradient values.
    concavity = 2 * center - left - right
    delta = np.divide(
        0.5 * (right - left), concavity, out=np.zeros_like(center), where=concavity > 0
    )
    d = np.abs(PROFILE_MM[None, 1:-1] + np.clip(delta, -0.5, 0.5) * STEP_MM - shift)
    ok = local & (d <= WINDOW_MM) & (concavity > 0)
    best = np.where(ok, center, -1).argmax(1)
    i = np.arange(len(best))
    return np.where(ok[i, best], d[i, best], np.inf)


def _profiles(gradient, threshold, uv, normal, weights, spacing):
    # Only count profiles whose full extent lies on this acquired slice.
    span = np.abs(normal / spacing) * PROFILE_MM[-1]
    valid = ((uv >= span) & (uv <= np.array(gradient.shape[1:]) - 1 - span)).all(1)
    uv, normal, weights = uv[valid], normal[valid], weights[valid]
    sums = np.zeros(5)
    for start in range(0, len(uv), 4096):
        batch = slice(start, start + 4096)
        n, w = normal[batch], weights[batch]
        xy = uv[batch, None, :] + PROFILE_MM[None, :, None] * (n / spacing)[:, None, :]
        response = np.abs(
            sum(
                nd.map_coordinates(field, xy.transpose(2, 0, 1), order=1) * n[:, i, None]
                for i, field in enumerate(gradient)
            )
        )
        a, d, b = (_peak(response, shift, threshold) for shift in (-CONTROL_MM, 0, CONTROL_MM))
        found = np.isfinite(d)
        control = 0.5 * (a <= TOLERANCE_MM) + 0.5 * (b <= TOLERANCE_MM)
        sums += [
            w.sum(),
            w[found].sum(),
            w[found] @ d[found],
            w[d <= TOLERANCE_MM].sum(),
            w @ control,
        ]
    return sums


def _metrics(sums):
    length, detected, distance, hits, shifted = map(float, sums)
    return {
        "profile_mm": length,
        "detected": detected / length if length else None,
        "mean_mm": distance / detected if detected else None,
        "on_edge": hits / length if length else None,
        "displaced": shifted / length if length else None,
    }


def _pair(raw):
    """Compare common planes, then give every sufficiently covered piece the same weight."""
    parts = {}
    common_parts = []
    for key, models in raw.items():
        matched = sorted(
            set.intersection(
                *[{k for k, s in rows.items() if s[0] > 0} for rows in models.values()]
            )
        )
        scores = {}
        for tag, rows in models.items():
            scores[tag] = _metrics(sum((rows[k] for k in matched), start=np.zeros(5)))
            scores[tag]["cuts"] = len(rows)
            scores[tag]["available_mm"] = float(sum(s[0] for s in rows.values()))
        parts[key] = {"planes_zero_based": matched, "models": scores}
        if all(s["profile_mm"] >= MIN_LENGTH_MM and s["detected"] > 0 for s in scores.values()):
            common_parts.append(key)
    summary = {}
    for tag in MODELS:
        summary[tag] = {
            m: float(np.mean([parts[k]["models"][tag][m] for k in common_parts]))
            if common_parts
            else None
            for m in ("detected", "on_edge", "displaced", "mean_mm")
        }
    return {"summary": summary, "common_parts": common_parts, "parts": parts}


def evaluate(models, image: Volume, matrix):
    """Input meshes are in source LPS mm. Matrix maps source LPS to image LPS."""
    matrix = np.asarray(matrix, dtype=float)
    rot = matrix[:3, :3]
    if (
        matrix.shape != (4, 4)
        or not np.isfinite(matrix).all()
        or not np.allclose(matrix[3], [0, 0, 0, 1])
        or np.linalg.det(rot) < 0
        or not np.allclose(rot.T @ rot, np.eye(3), atol=1e-6)
    ):
        raise ValueError("Expected a rigid registration without reflection")
    if not np.allclose(image.direction[:, :2].T @ image.direction[:, :2], np.eye(2), atol=1e-5):
        raise ValueError("Expected orthogonal in-plane axes")
    spacing = np.array(image.spacing[:2])
    keys = sorted(set.union(*(set(models[tag]) for tag in MODELS)))
    raw = {key: {tag: {} for tag in MODELS} for key in keys}
    # Transform only once per model. The acquired stacks have the slice axis last.
    projected = []
    for tag in MODELS:
        for key, mesh in models[tag].items():
            xyz = image.patient_to_index(transform(matrix, mesh.points))
            if len(xyz) and len(mesh.triangles):
                projected.append(
                    (raw[key][tag], xyz, mesh.triangles, xyz[:, 2].min(), xyz[:, 2].max())
                )
    for k in range(image.shape[2]):
        gradient, threshold = _gradient(image.data[:, :, k], spacing)
        for row, xyz, faces, low, high in projected:
            if low <= k < high:
                uv, n, w = _sample(*_segments(xyz, faces, k), spacing)
                if len(w):
                    row[k] = _profiles(gradient, threshold, uv, n, w, spacing)
    return _pair(raw)


def run(base: Path, out: Path):
    reg = json.loads((base / "registration.json").read_text())
    paths = {tag: out / (tag + ".npz") for tag in MODELS}
    models = {tag: read(path) for tag, path in paths.items()}
    series = {"source": np.eye(4)}
    series.update(
        {
            key: step["matrix"]
            for key, step in reg["series"].items()
            if step["accepted"] and (key in {"cross", "stir"} or re.fullmatch(r"ax\d+", key))
        }
    )
    report = {
        "method": "Exact plane cuts. Length-weighted in-plane derivative profiles. Equal part means on common planes. Contrast only.",
        "parameters": {
            "sample_step_mm": STEP_MM,
            "sigma_mm": SIGMA_MM,
            "tolerance_mm": TOLERANCE_MM,
            "window_mm": WINDOW_MM,
            "control_mm": CONTROL_MM,
            "min_common_length_mm": MIN_LENGTH_MM,
            "gradient_floor": "max(P75,0.15*P99) of per-slice gradient magnitudes",
        },
        "sha256": {tag: sha256_file(path) for tag, path in paths.items()},
        "series": {},
    }
    for key, matrix in series.items():
        path = base / (key + ".nii.gz")
        if sha256_file(path) != reg["inputs"][path.name]:
            raise ValueError("Image changed after registration")
        result = evaluate(models, load_nifti(path), matrix)
        report["series"][key] = result
        print(key, len(result["common_parts"]), result["summary"], flush=True)
    (out / "linecheck.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
