"""Map reproducible edge positions on acquired MR planes to a fixed surface."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import numpy as np
from scipy import ndimage as nd

from trasluz.core.hashing import sha256_file, sidecar_path, verify_sidecar, write_sidecar

LAB = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(LAB), str(LAB / "v4")]
from refine import fit_views
from surface import read, transform

CLASSES = ("insufficient", "single", "corroborated", "conflict")
DISTANCE_MM = 0.85
MAX_INTERVAL_FRACTION = 0.25
MIN_PROJECTION = 0.75
SIGMAS_MM = (0.40, 0.65)
STEP_MM = 0.20
T = STEP_MM * np.arange(-12, 13)
MAX_PEAK_MM = 1.5
MIN_COSINE = 0.80
RIVAL_RATIO = 0.80
SCALE_TOL_MM = 0.35
VIEW_TOL_MM = 0.45
MIN_SEPARATION_DEG = 40.0
ALIGNED_MM = 0.5


def geometry(image, matrix, vertices, normals):
    """Intersect a local mesh tangent with the nearest acquired pixel-centre plane."""
    m = np.asarray(matrix, float)
    r = m[:3, :3] if m.shape == (4, 4) else None
    if (
        r is None
        or not np.isfinite(m).all()
        or not np.allclose(m[3], [0, 0, 0, 1])
        or not np.allclose(r.T @ r, np.eye(3), atol=1e-6)
        or np.linalg.det(r) < 0
    ):
        raise ValueError("Rigid proper registration required")
    if not np.allclose(image.direction.T @ image.direction, np.eye(3), atol=1.0e-5):
        raise ValueError("Orthogonal voxel axes required")
    pitch = np.array(image.spacing)
    index = image.patient_to_index(transform(m, vertices))
    local = normals @ r.T @ image.direction
    k = np.rint(index[:, 2]).astype(int)
    dz = (k - index[:, 2]) * pitch[2]
    g = np.linalg.norm(local[:, :2], axis=1)
    valid = (
        (k >= 0)
        & (k < image.shape[2])
        & (g >= MIN_PROJECTION)
        & (abs(dz) <= min(DISTANCE_MM, pitch[2] * MAX_INTERVAL_FRACTION))
    )
    ids = np.flatnonzero(valid)
    # The nearest point on the plane is generally off the interface for tilted normals.
    direction = local[ids, :2] / g[ids, None]
    centre = index[ids, :2] - direction * (dz[ids] * local[ids, 2] / g[ids])[:, None] / pitch[:2]
    span = T[-1] * abs(direction) / pitch[:2]
    margin = np.ceil(2 * max(SIGMAS_MM) / pitch[:2])
    ok = (
        (centre >= span + margin) & (centre <= np.array(image.shape[:2]) - 1 - span - margin)
    ).all(1)
    return ids[ok], k[ids[ok]], centre[ok], direction[ok], g[ids[ok]], r.T @ image.direction[:, 2]


def gradients(frame, pitch, sigma):
    # Physical derivatives on ONE plane. Never use gradients through slice gaps.
    smoothed = nd.gaussian_filter(frame.astype("f"), sigma / pitch)
    x, y = np.gradient(smoothed, *pitch)
    mag = np.hypot(x, y)
    p50, p80, p99 = np.percentile(mag, [50, 80, 99])
    floor = max(p80, 0.20 * p99, p50 + 1.5 * np.median(abs(mag - p50)))
    return x, y, floor


def peak(fields, xy, direction):
    x, y, floor = fields
    gx, gy = [nd.map_coordinates(a, xy, order=1) for a in (x, y)]
    dot = gx * direction[:, 0, None] + gy * direction[:, 1, None]
    strength = abs(dot)
    i = np.arange(len(dot))
    j = strength.argmax(axis=1).clip(1, len(T) - 2)
    left, top, right = [strength[i, j + d] for d in (-1, 0, 1)]
    curve = 2 * top - left - right
    delta = 0.5 * (right - left) / np.maximum(curve, 1.0e-12)
    pos = T[j] + STEP_MM * np.clip(delta, -0.5, 0.5)
    local = (strength[:, 1:-1] >= strength[:, :-2]) & (strength[:, 1:-1] >= strength[:, 2:])
    # Include the profile ends as possible competitors, even if a stronger peak lies off-screen.
    rivals = np.pad(local, ((0, 0), (1, 1)), constant_values=True) & (abs(T - pos[:, None]) >= 0.8)
    rival = np.where(rivals, strength, 0.0).max(axis=1)
    valid = (
        (top > floor)
        & (top >= MIN_COSINE * np.hypot(gx[i, j], gy[i, j]))
        & (curve > 0)
        & (abs(pos) <= MAX_PEAK_MM)
        & (rival < RIVAL_RATIO * top)
    )
    return pos, np.sign(dot[i, j]), valid


def observe(image, matrix, vertices, normals):
    """Return signed normal offsets in mm. NaN means this view abstained."""
    if min(image.shape[:2]) < 3 or not np.isfinite(image.data).all():
        raise ValueError("Expected finite image planes")
    ids, k, centre, direction, g, axis = geometry(image, matrix, vertices, normals)
    pitch = np.array(image.spacing[:2])
    result = np.full(len(vertices), np.nan)
    nscale = [0] * len(SIGMAS_MM)
    for plane in np.unique(k):
        members = np.flatnonzero(k == plane)
        fields = [gradients(image.data[:, :, plane], pitch, s) for s in SIGMAS_MM]
        for start in range(0, len(members), 4096):
            batch = members[start : start + 4096]
            u = direction[batch]
            xy = (centre[batch, None, :] + T[None, :, None] * u[:, None, :] / pitch).transpose(
                2, 0, 1
            )
            a, b = [peak(field, xy, u) for field in fields]
            nscale[0] += int(a[2].sum())
            nscale[1] += int(b[2].sum())
            keep = a[2] & b[2] & (a[1] == b[1]) & (abs(a[0] - b[0]) <= SCALE_TOL_MM)
            # A unit displacement along the in-plane profile advances g mm along the normal.
            d = 0.5 * (a[0] + b[0]) * g[batch]
            result[ids[batch[keep]]] = d[keep]
    return (
        result,
        axis,
        {
            "eligible": len(ids),
            "peaks_by_scale": nscale,
            "retained": int(np.isfinite(result).sum()),
        },
    )


def aggregate(rows):
    """Require separate orientation families. Multiple axial stacks count only once."""
    if not rows:
        raise ValueError("No observations")
    fields = np.stack([r[1] for r in rows])
    valid = np.isfinite(fields)
    code = valid.any(0).astype("u1")
    lo = np.full(code.shape, np.inf)
    hi = np.full(code.shape, -np.inf)
    limit = np.cos(np.deg2rad(MIN_SEPARATION_DEG))
    for i, (name, di, axis) in enumerate(rows):
        for j, (other, dj, alternate) in enumerate(rows[:i]):
            if (
                (name.startswith("fit") and other.startswith("fit"))
                or name == other
                or abs(axis @ alternate) > limit
            ):
                continue
            ok = valid[i] & valid[j]
            lo[ok] = np.minimum(lo[ok], np.minimum(di[ok], dj[ok]))
            hi[ok] = np.maximum(hi[ok], np.maximum(di[ok], dj[ok]))
    repeated = np.isfinite(lo)
    code[repeated] = 2
    code[repeated & (hi - lo > VIEW_TOL_MM)] = 3
    shift = np.zeros(code.shape, dtype="f")
    choose = code == 2
    # Midrange bounds the effect of repeated, correlated planes in one stack family.
    shift[choose] = 0.5 * (lo[choose] + hi[choose])
    return code, shift


def surface_data(mesh):
    area = mesh.area_vectors()
    t = mesh.triangles.ravel()
    n = len(mesh.points)
    weights = np.bincount(t, weights=np.repeat(np.linalg.norm(area, axis=1) / 3, 3), minlength=n)
    if not len(t) or not weights.sum() > 0:
        raise ValueError("No surface area")
    v = np.stack([np.bincount(t, weights=np.repeat(col, 3), minlength=n) for col in area.T], axis=1)
    # Leave isolated or cancelling normals at zero so they never pass the projection test.
    return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1.0e-12), weights


def summary(code, shift, area):
    counts = np.bincount(code, minlength=4)
    fractions = np.bincount(code, weights=area, minlength=4) / area.sum()
    mask = code == 2
    return {
        "vertices": len(code),
        "area_mm2": float(area.sum()),
        "counts": dict(zip(CLASSES, counts.tolist(), strict=True)),
        "area_fraction": dict(zip(CLASSES, fractions.tolist(), strict=True)),
        "corroborated_mean_abs_mm": float(np.average(abs(shift[mask]), weights=area[mask]))
        if mask.any()
        else None,
        "corroborated_aligned_fraction": float(
            np.average(abs(shift[mask]) <= ALIGNED_MM, weights=area[mask])
        )
        if mask.any()
        else None,
    }


def analyse(parts, views):
    if not parts:
        raise ValueError("Empty mesh archive")
    points = np.concatenate([m.points for m in parts.values()])
    normals, area = map(
        np.concatenate, zip(*(surface_data(m) for m in parts.values()), strict=True)
    )
    rows = []
    details = {}
    for name, image, matrix in views:
        d, axis, record = observe(image, matrix, points, normals)
        details[name] = record
        rows.append((name, d, axis))
    code, shift = aggregate(rows)
    stats = {}
    arrays = {}
    start = 0
    for name, mesh in parts.items():
        s = slice(start, start + len(mesh.points))
        if "__" in name or not name:
            raise ValueError("Invalid part key")
        arrays[name] = code[s]
        arrays[name + "__shift"] = shift[s]
        stats[name] = summary(code[s], shift[s], area[s])
        start = s.stop
    return {"views": details, "parts": stats, "total": summary(code, shift, area)}, arrays


def run(base, axial_fit, model_npz, out):
    digest = verify_sidecar(model_npz)
    dirs = {"base": base, "axial_fit": axial_fit}
    reg = {k: json.loads((p / "registration.json").read_text()) for k, p in dirs.items()}
    if "cross" not in reg["base"]["series"]:
        raise ValueError("Missing cross registration status")
    for name in reg["axial_fit"]["series"]:
        if name.startswith("fit") and not re.fullmatch("fit[0-9]+", name):
            raise ValueError("Unexpected fit series")
    for k, path in dirs.items():
        if sidecar_path(path / "registration.json").exists():
            verify_sidecar(path / "registration.json")
        for fname in ("source.nii.gz", "native.nii.gz"):
            if (
                not reg["base"]["inputs"][fname]
                == reg[k]["inputs"][fname]
                == sha256_file(path / fname)
            ):
                raise ValueError("Mismatched base and axial study")
    report, arrays = analyse(read(model_npz), fit_views(base, axial_fit))
    out.mkdir(mode=0o700, parents=True, exist_ok=True)
    archive = out / "support.npz"
    if archive.resolve() == model_npz.resolve():
        raise ValueError("Output cannot replace the model")
    np.savez_compressed(archive, **arrays)
    report.update(
        model_sha256=digest,
        support_sha256=write_sidecar(archive),
        registration_sha256={k: sha256_file(p / "registration.json") for k, p in dirs.items()},
        classes=list(CLASSES),
        parameters={
            "max_centre_mm": DISTANCE_MM,
            "max_interval_fraction": MAX_INTERVAL_FRACTION,
            "min_projection": MIN_PROJECTION,
            "smoothing_mm": SIGMAS_MM,
            "normal_profile_step_mm": STEP_MM,
            "max_peak_mm": MAX_PEAK_MM,
            "min_gradient_cosine": MIN_COSINE,
            "max_rival_ratio": RIVAL_RATIO,
            "scale_tolerance_mm": SCALE_TOL_MM,
            "view_tolerance_mm": VIEW_TOL_MM,
            "min_separation_deg": MIN_SEPARATION_DEG,
            "aligned_mm": ALIGNED_MM,
        },
        note="Edge positions only. Shift is a signed residual along the mesh normal in mm for class 2, zero elsewhere. This experiment never moves the mesh.",
    )
    path = out / "support.json"
    path.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    write_sidecar(path)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("base", "axial_fit", "model_npz", "out"):
        parser.add_argument(argument, type=Path)
    result = run(**vars(parser.parse_args()))
    print(json.dumps(result["total"], indent=2, allow_nan=False))
