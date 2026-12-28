"""Audit intersections between acquired slice centres. Never fit or change a transform."""

import argparse
import json
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy.ndimage import gaussian_filter1d, map_coordinates

from trasluz.core.hashing import sha256_file, write_sidecar
from trasluz.core.volume import Volume, load_nifti

# A fixed physical window and the same abscissae for all probes within a pair.
STEP_MM = 0.5
RADIUS_MM = 50.0
MIN_SPAN_MM = 25.0
MIN_ANGLE_DEG = 15.0
MIN_RANGE_FRACTION = 0.035
FINE_MM, BACKGROUND_MM = 0.65, 5.0
PROBES_MM = (-2.0, -1.0, -0.5, 0.5, 1.0, 2.0)
AXES = ("L", "P", "S")


@dataclass(frozen=True)
class Stack:
    volume: Volume
    matrix: np.ndarray
    pose: str
    span: float

    @property
    def to_index(self):
        # Both registrations map FROM the common LPS frame TO the image LPS frame.
        return np.linalg.inv(self.volume.affine) @ self.matrix


def prepared(volume, matrix, pose="accepted"):
    matrix = np.asarray(matrix, dtype=float)
    if (
        matrix.shape != (4, 4)
        or not np.isfinite(matrix).all()
        or not np.allclose(matrix[3], (0, 0, 0, 1))
        or not np.allclose(matrix[:3, :3].T @ matrix[:3, :3], np.eye(3), atol=1e-6)
        or np.linalg.det(matrix[:3, :3]) < 0
    ):
        raise ValueError("Expected a proper rigid registration")
    if not np.isfinite(volume.data).all() or min(volume.shape) < 1:
        raise ValueError("Empty or non-finite stack")
    # Use the actual slice array, with the acquisition axis last as in align.py.
    low, high = np.percentile(volume.data, (1, 99))
    return Stack(volume, matrix, pose, float(high - low))


def direction(a, b):
    normals = np.stack([s.to_index[2, :3] for s in (a, b)])
    normals /= np.linalg.norm(normals, axis=1, keepdims=True)
    axis = np.cross(*normals)
    angle = np.degrees(np.arcsin(np.clip(np.linalg.norm(axis), 0, 1)))
    if angle < MIN_ANGLE_DEG:
        return float(angle), None
    return float(angle), axis / np.linalg.norm(axis)


def line_centres(a, b, pairs, shift):
    """Closest point on each plane intersection to the fixed unperturbed B centre.

    A positive displacement moves the location of stack B in the common reference,
    so a physical point x is read from B at index B.to_index(x - shift).
    """
    p, q = a.to_index, b.to_index
    centre = np.linalg.inv(q) @ np.r_[(np.asarray(b.volume.shape) - 1) / 2, 1.0]
    normals = np.stack((p[2, :3], q[2, :3]))
    targets = pairs - np.array([p[2, 3], q[2, 3] - q[2, :3] @ shift])
    # The least-norm correction is orthogonal to the shared line direction.
    return centre[:3] + (targets - normals @ centre[:3]) @ np.linalg.pinv(normals).T


def _coordinates(stack, centres, axis, offsets):
    transform = stack.to_index
    middle = centres @ transform[:2, :3].T + transform[:2, 3]
    step = transform[:2, :3] @ axis
    xy = middle[:, None, :] + offsets[None, :, None] * step
    upper = np.array(stack.volume.shape[:2]) - 1
    visible = np.all((xy >= -1e-7) & (xy <= upper + 1e-7), axis=2)
    return np.clip(xy, 0, upper), visible


def _read(stack, xy, planes):
    # Bilinear interpolation in just two dimensions, even for tilted slices.
    profile = np.empty(xy.shape[:2], float)
    for k in np.unique(planes):
        use = planes == k
        profile[use] = map_coordinates(
            stack.volume.data[:, :, k],
            xy[use].transpose(2, 0, 1),
            order=1,
            output=np.float64,
            mode="nearest",
        )
    return profile


def _filter(raw, common, span):
    """Filter along a line only. Hold boundary values outside the common support."""
    valid = common[None, :, :]
    lo = common.argmax(1)
    hi = common.shape[1] - 1 - common[:, ::-1].argmax(1)
    index = np.clip(np.arange(common.shape[1]), lo[:, None], hi[:, None])
    profiles = np.take_along_axis(raw, index[None, :, :], axis=2)
    low, high = np.nanpercentile(np.where(valid, profiles, np.nan), (5, 95), axis=2)
    usable = (high - low) > max(1e-10, MIN_RANGE_FRACTION * span)
    robust = np.clip(profiles, low[:, :, None], high[:, :, None])
    fine = gaussian_filter1d(robust, FINE_MM / STEP_MM, axis=2, mode="nearest")
    detail = fine - gaussian_filter1d(robust, BACKGROUND_MM / STEP_MM, axis=2, mode="nearest")
    return fine, detail, usable


def _correlation(a, b, common):
    def unit(x):
        centred = (
            x - np.sum(x * common, axis=2, keepdims=True) / common.sum(1)[None, :, None]
        ) * common
        length = np.linalg.norm(centred, axis=2, keepdims=True)
        return centred / np.where(length > 1e-10, length, np.nan)

    return np.clip(np.sum(unit(a) * unit(b), axis=2), -1, 1)


def _summary(intensity, detail):
    q25, med, q75 = np.percentile(detail, [25, 50, 75])
    return {
        "lines": len(detail),
        "median_ncc": float(np.median(intensity)),
        "median_detail_ncc": float(med),
        "detail_iqr": [float(q25), float(q75)],
    }


def compare(a: Stack, b: Stack):
    """Photometric sensitivity for stack B translated along each reference LPS axis."""
    angle, axis = direction(a, b)
    coverage = {
        "possible_lines": a.volume.shape[2] * b.volume.shape[2],
        "intersecting_in_window": 0,
        "common_span_lines": 0,
        "usable_lines": 0,
        "usable_fraction": 0.0,
        "common_support_mm": 0.0,
    }
    result = {
        "angle_deg": angle,
        "coverage": coverage,
        "baseline": None,
        "strongest_probe": None,
        "probes": [],
        "by_slice_b": [],
    }
    if axis is None:
        return {**result, "status": "near_parallel"}
    pairs = np.indices((a.volume.shape[2], b.volume.shape[2])).reshape(2, -1).T
    probes = [("origin", 0.0, np.zeros(3))] + [
        (name, mm, axis_id * mm)
        for name, axis_id in zip(AXES, np.eye(3), strict=True)
        for mm in PROBES_MM
    ]
    offsets = np.arange(-RADIUS_MM, RADIUS_MM + STEP_MM / 2, STEP_MM)
    common = np.ones((len(pairs), len(offsets)), dtype=bool)
    left, right = [], []
    for name, _, shift in probes:
        centres = line_centres(a, b, pairs, shift)
        qa, va = _coordinates(a, centres, axis, offsets)
        qb, vb = _coordinates(b, centres - shift, axis, offsets)
        common &= va & vb
        if name == "origin":
            coverage["intersecting_in_window"] = int(common.any(1).sum())
        left.append(_read(a, qa, pairs[:, 0]))
        right.append(_read(b, qb, pairs[:, 1]))

    # Only complete, paired spans may enter a comparison.
    usable = (common.sum(1) - 1) * STEP_MM >= MIN_SPAN_MM
    coverage["common_span_lines"] = int(usable.sum())
    if not usable.any():
        return {**result, "status": "no_common_span"}
    common = common[usable]
    pairs = pairs[usable]
    ai, ad, ag = _filter(np.stack(left)[:, usable, :], common, a.span)
    bi, bd, bg = _filter(np.stack(right)[:, usable, :], common, b.span)
    intensity = _correlation(ai, bi, common)
    detail = _correlation(ad, bd, common)
    informed = (ag & bg & np.isfinite(intensity) & np.isfinite(detail)).all(0)
    if not informed.any():
        return {**result, "status": "no_informative_line"}
    intensity = intensity[:, informed]
    detail = detail[:, informed]
    pairs = pairs[informed]
    coverage["usable_lines"] = len(pairs)
    coverage["usable_fraction"] = len(pairs) / coverage["possible_lines"]
    coverage["common_support_mm"] = float(((common[informed].sum(1) - 1) * STEP_MM).sum())
    result["baseline"] = _summary(intensity[0], detail[0])
    for i, (name, mm, _) in enumerate(probes[1:], 1):
        delta = detail[i] - detail[0]
        result["probes"].append(
            {
                "axis": name,
                "mm": mm,
                **_summary(intensity[i], detail[i]),
                "median_paired_detail_delta": float(np.median(delta)),
                "fraction_improved": float(np.mean(delta > 0)),
            }
        )
    result["strongest_probe"] = max(
        result["probes"], key=lambda row: row["median_paired_detail_delta"]
    )
    for k in range(b.volume.shape[2]):
        mask = pairs[:, 1] == k
        result["by_slice_b"].append(
            {"slice": k + 1, "lines": 0}
            if not mask.any()
            else {"slice": k + 1, **_summary(intensity[0, mask], detail[0, mask])}
        )
    result["status"] = "evaluated"
    return result


def run(base: Path, out: Path, axial_fit: Path | None = None, *, audit_rejected=False):
    root = base / "registration.json"
    reg = json.loads(root.read_text())
    records = {"base": sha256_file(root)}
    requests = []
    if "cross" in reg["series"]:
        requests.append((base, reg, "source", base, reg, "cross"))
    for name in sorted(reg["series"]):
        if re.fullmatch(r"ax\d+", name):
            for anchor in ["source", "cross"]:
                if anchor == "source" or anchor in reg["series"]:
                    requests.append((base, reg, anchor, base, reg, name))
    if axial_fit is not None:
        fit_path = axial_fit / "registration.json"
        fit = json.loads(fit_path.read_text())
        records["axial_fit"] = sha256_file(fit_path)
        for filename in ("source.nii.gz", "native.nii.gz"):
            if not (
                reg["inputs"][filename]
                == fit["inputs"][filename]
                == sha256_file(base / filename)
                == sha256_file(axial_fit / filename)
            ):
                raise ValueError("Base and axial folders do not share inputs")
        for name in sorted(fit["series"]):
            if re.fullmatch(r"fit\d+", name):
                requests.append((base, reg, "t1", axial_fit, fit, name))
    report = {
        "registration_sha256": records,
        "input_sha256": {},
        "method": "Slice-centre intersections. Robust intensity and detail correlation with fixed paired support. Sensitivity only.",
        "parameters": {
            "step_mm": STEP_MM,
            "window_radius_mm": RADIUS_MM,
            "min_span_mm": MIN_SPAN_MM,
            "min_angle_deg": MIN_ANGLE_DEG,
            "probe_mm": PROBES_MM,
            "fine_mm": FINE_MM,
            "background_mm": BACKGROUND_MM,
            "min_range_fraction": MIN_RANGE_FRACTION,
            "audit_rejected": audit_rejected,
        },
        "pairs": {},
    }
    cache = {}

    def stack(folder, registration, name):
        if name not in cache:
            filename = name + ".nii.gz"
            image = folder / filename
            digest = sha256_file(image)
            if registration["inputs"][filename] != digest:
                raise ValueError("Input changed after registration")
            report["input_sha256"][name] = digest
            row = (
                registration["series"][name]
                if name != "source"
                else {"accepted": True, "matrix": np.eye(4)}
            )
            if row.get("matrix") is None:
                pose = "rejected_identity"
                matrix = np.eye(4)
            else:
                pose = "accepted" if row.get("accepted") is True else "rejected_candidate"
                matrix = row["matrix"]
            cache[name] = prepared(load_nifti(image), matrix, pose)
        return cache[name]

    for first, reg_a, k, second, reg_b, j in requests:
        a = stack(first, reg_a, k)
        b = stack(second, reg_b, j)
        eligible = a.pose == b.pose == "accepted"
        item = {"a": k, "b": j, "pose_a": a.pose, "pose_b": b.pose, "eligible": eligible}
        if eligible or audit_rejected:
            item.update(compare(a, b))
        else:
            item.update(status="skipped_rejected")
        key = f"{k}__{j}"
        report["pairs"][key] = item
        print(
            key,
            item["status"],
            "eligible" if eligible else "rejected",
            item.get("baseline"),
            flush=True,
        )
    out.mkdir(parents=True, exist_ok=True)
    path = out / "crossings.json"
    path.write_text(json.dumps(report, allow_nan=False, indent=2) + "\n")
    write_sidecar(path)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("axial_fit", type=Path, nargs="?")
    parser.add_argument("--audit-rejected", action="store_true")
    run(**vars(parser.parse_args()))
