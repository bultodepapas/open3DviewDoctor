"""Inspect repeatable focal dark contrast in accepted native axial T2 planes.

Only pixel observations are returned. These do not establish tissue identity.
"""

import argparse
import itertools
import json
import re
import sys
import tempfile
from pathlib import Path

import numpy as np
from scipy import ndimage as ndi
from scipy.spatial.distance import cdist

from trasluz.core.hashing import sha256_file, verify_sidecar, write_sidecar
from trasluz.core.volume import load_nifti
from trasluz.mesh.surface import TriangleMesh

HERE = Path(__file__).resolve().parent
V4 = HERE.parent / "v4"
sys.path.insert(0, str(V4))
from forward import project
from locator import direction, encode

sys.path.pop(0)

# First trial determines all coordinates. Two others perturb scale and threshold.
PROFILES = ((1.0, 0.10), (0.87, 0.08), (1.13, 0.12))
SCALES = (0.3, 0.5, 0.7)
MARGIN_MM = 1.6
MIN_OCCUPANCY = 0.85
TRIAL_RADIUS_MM = 0.65
NEIGHBOR_RADIUS_MM = 1.5
MAX_STEP_MM = 6.0
MAX_GAP_MM = 2.0
ANGLES = np.arange(8) * np.pi / 4
RING = 1.4 * np.stack((np.cos(ANGLES), np.sin(ANGLES)), axis=-1)


def peaks(image, eligible, pitch, factor, cutoff):
    """Native pixel maxima of the strongest signed difference of Gaussians."""
    scores = []
    floors = []
    for s in SCALES:
        sigma = s * factor / pitch
        near = ndi.gaussian_filter(image, sigma)
        dog = ndi.gaussian_filter(image, 2.4 * sigma) - near
        values = dog[eligible]
        # A relative floor and a robust local dispersion floor must both pass.
        mad = np.median(np.abs(values - np.median(values)))
        floors.append(max(cutoff, 3 * 1.4826 * mad))
        scores.append(dog)
    score = np.max(np.where(np.array(scores) >= np.array(floors)[:, None, None], scores, 0), axis=0)
    ij = np.argwhere(eligible & (score > 0) & (score == ndi.maximum_filter(score, size=3)))
    if not len(ij):
        return []
    # Suppress straight boundaries and ridges lacking a bright surrounding ring.
    smooth = ndi.gaussian_filter(image, 0.28 / pitch)
    ring = ndi.map_coordinates(smooth, (ij[:, None, :] + RING / pitch).transpose(2, 0, 1), order=1)
    center = smooth[tuple(ij.T)]
    diff = ring - center[:, None]
    good = (diff > cutoff * 0.65).sum(axis=1) >= 7
    found = []
    for i in np.argsort(-score[tuple(ij.T)], kind="stable"):
        if good[i] and all(np.linalg.norm((p - ij[i]) * pitch) >= 1.2 for p, _ in found):
            found.append((ij[i], float(np.median(diff[i]))))
    return found


def support(a, b, pitch, radius):
    """Mutual nearest, within physical tolerance, with ambiguous ties removed."""
    if not a or not b:
        return []
    d = cdist(np.array(a) * pitch, np.array(b) * pitch)
    nearest = (d == d.min(0)) & (d == d.min(1, keepdims=True))
    unique = (np.isclose(d, d.min(0)).sum(0) == 1) & (
        np.isclose(d, d.min(1, keepdims=True)).sum(1, keepdims=True) == 1
    )
    return np.argwhere(nearest & unique & (d <= radius))


def plane(data, mask, pitch, k):
    row = {
        "k": k,
        "points": [],
        "raw": 0,
        "stable": 0,
        "eligible_mm2": 0.0,
        "status": "insufficient_interior",
        "trials": [0] * len(PROFILES),
    }
    if not mask.any():
        return row
    # Leave enough image context around the cropped mask for all filter kernels.
    halo = np.ceil(8 / pitch).astype(int)
    coords = np.argwhere(mask)
    start = np.maximum(coords.min(0) - halo, 0)
    crop = tuple(map(slice, start, coords.max(0) + halo + 1))
    dist = ndi.distance_transform_edt(np.pad(mask[crop], 1), sampling=pitch)[1:-1, 1:-1]
    eligible = dist >= MARGIN_MM + np.linalg.norm(pitch) / 2
    row["eligible_mm2"] = float(eligible.sum() * np.prod(pitch))
    if eligible.sum() < 16:
        return row
    lo, hi = np.percentile(data, (1, 99.8))
    span = hi - lo if hi > lo else float(data.max()) - float(data.min())
    if span <= 0:
        row["status"] = "constant_intensity"
        return row
    row["status"] = "evaluated"
    image = (data[crop].astype(float) - lo) / span
    trials = [peaks(image, eligible, pitch, *profile) for profile in PROFILES]
    row["trials"] = list(map(len, trials))
    row["raw"] = len(trials[0])
    ref = [ij for ij, _ in trials[0]]
    repeats = [1] * len(ref)
    for trial in trials[1:]:
        for i, _ in support(ref, [ij for ij, _ in trial], pitch, TRIAL_RADIUS_MM):
            repeats[i] += 1
    for (ij, contrast), n in zip(trials[0], repeats, strict=True):
        if n >= 2:
            x, y = ij + start
            row["points"].append(
                {"x": int(x), "y": int(y), "repeats": n, "contrast": contrast, "neighbors": 0}
            )
    row["stable"] = len(row["points"])
    return row


def inspect_stack(image, mask, thickness):
    """Return only observations with support in an adjacent plane of this stack."""
    if not np.isfinite(thickness) or thickness <= 0:
        raise ValueError("Expected measured positive slice thickness")
    if image.shape != mask.shape or not np.isfinite(image.data).all():
        raise ValueError("Invalid image or projected mask")
    pitch = np.asarray(image.spacing[:2])
    step = image.spacing[2]
    rows = [plane(image.data[..., k], mask[..., k], pitch, k) for k in range(image.shape[2])]
    adjacent = step <= MAX_STEP_MM + 1e-5 and step - thickness <= MAX_GAP_MM + 1e-5
    if adjacent:
        for left, right in itertools.pairwise(rows):
            a, b = left["points"], right["points"]
            xy = [[(p["x"], p["y"]) for p in group] for group in (a, b)]
            for i, j in support(*xy, pitch, NEIGHBOR_RADIUS_MM):
                a[i]["neighbors"] += 1
                b[j]["neighbors"] += 1
    for row in rows:
        row["points"] = [p for p in row["points"] if p["neighbors"]]
    counts = {s: sum(row[s] for row in rows) for s in ("raw", "stable")}
    counts["confirmed"] = sum(len(row["points"]) for row in rows)
    return {
        "accepted": True,
        "shape": image.shape,
        "spacing": image.spacing,
        "thickness_mm": thickness,
        "adjacency_available": adjacent and len(rows) > 1,
        "slices": rows,
        "counts": counts,
    }


def viewer_record(image, mask, report, name):
    # Centre and field for a common in-plane crop. Never shift each neighbour separately.
    ij = np.argwhere(mask.any(axis=2))
    lo, hi = (ij.min(0), ij.max(0)) if len(ij) else (np.zeros(2), np.array(image.shape[:2]) - 1)
    x, y = image.direction[:, :2].T
    return {
        "number": int(name[2:]),
        "center": ((lo + hi) / 2).tolist(),
        "size": max(36.0, float(np.max((hi - lo + 1) * image.spacing[:2])) + 8),
        "scans": encode(image),
        "sides": [direction(u) for u in (-x, x, -y, y)],
        "report": report,
    }


def write_viewer(stacks, out):
    template = (HERE / "raices.html").read_text()
    css = (V4 / "projection.html").read_text().split("<style>", 1)[1].split("</style>", 1)[0]
    html = template.replace("/*BASE*/", css).replace(
        "/*TOKENS*/", (HERE.parents[2] / "design/tokens.css").read_text()
    )
    payload = json.dumps(stacks, allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")
    path = out / "raices.html"
    with tempfile.NamedTemporaryFile("w", dir=out, delete=False, encoding="utf-8") as f:
        f.write(html.replace("<!--PAYLOAD-->", payload))
    Path(f.name).replace(path)
    write_sidecar(path)


def run(base, out):
    reg_file = base / "registration.json"
    reg = json.loads(reg_file.read_text())
    acq_file = out / "acquisition.json"
    model = out / "final.npz"
    inputs = {
        reg_file.name: sha256_file(reg_file),
        acq_file.name: verify_sidecar(acq_file),
        model.name: verify_sidecar(model),
    }
    pose = out / "pose.json"
    if pose.exists():
        inputs[pose.name] = verify_sidecar(pose)
        if json.loads(pose.read_text())["registration_sha256"]["base"] != inputs[reg_file.name]:
            raise ValueError("Registration changed after pose audit")
    acq = json.loads(acq_file.read_text())
    with np.load(model, allow_pickle=False) as src:
        pts, faces = src["spinal_canal__v"], src["spinal_canal__f"]
        if not np.isfinite(pts).all() or faces.dtype.kind not in "iu":
            raise ValueError("Invalid canal mesh")
        canal = TriangleMesh(pts, faces)
    result = {
        "kind": "unlabelled_focal_dark_contrast",
        "inputs": inputs,
        "parameters": {
            "trials": len(PROFILES),
            "scale_factor_threshold": PROFILES,
            "scales_mm": SCALES,
            "margin_mm": MARGIN_MM,
            "min_occupancy": MIN_OCCUPANCY,
            "trial_radius_mm": TRIAL_RADIUS_MM,
            "neighbor_radius_mm": NEIGHBOR_RADIUS_MM,
            "max_step_mm": MAX_STEP_MM,
            "max_gap_mm": MAX_GAP_MM,
        },
        "series": {},
    }
    stacks = []
    for name, row in sorted(reg["series"].items()):
        if not re.fullmatch(r"ax[0-9]+", name):
            continue
        if row.get("accepted") is not True:
            result["series"][name] = {"accepted": False}
            continue
        path = base / (name + ".nii.gz")
        inputs[path.name] = sha256_file(path)
        if inputs[path.name] != reg["inputs"][path.name]:
            raise ValueError("Axial T2 image changed since registration")
        image = load_nifti(path)
        info = acq[name]
        if (
            info.get("accepted") is not True
            or list(image.shape) != info["shape"]
            or not np.allclose(image.spacing, info["spacing"], atol=2e-5)
            or not np.allclose(image.direction, info["direction"], atol=2e-5)
            or np.argmax(np.abs(image.direction[:, 2])) != 2
        ):
            raise ValueError("Expected matching accepted axial acquisition")
        thickness = float(info["thickness_mm"])
        center = project(canal, image, row["matrix"], 0, sigma_mm=0)
        slab = project(canal, image, row["matrix"], thickness, sigma_mm=0)
        mask = (center > 0.5) & (slab >= MIN_OCCUPANCY)
        result["series"][name] = inspect_stack(image, mask, thickness)
        stacks.append(viewer_record(image, mask, result["series"][name], name))
    write_viewer(sorted(stacks, key=lambda s: s["number"]), out)
    path = out / "roots.json"
    with tempfile.NamedTemporaryFile("w", dir=out, delete=False, encoding="utf-8") as f:
        f.write(json.dumps(result, indent=2, allow_nan=False))
    Path(f.name).replace(path)
    write_sidecar(path)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    run(args.base, args.out)
