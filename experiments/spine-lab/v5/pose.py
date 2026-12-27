"""Propose bounded translations from acquired MR slice intersections. Read-only inputs."""

import argparse
import json
import re
import sys
from itertools import product
from pathlib import Path

import numpy as np

from trasluz.core.hashing import sha256_file, write_sidecar
from trasluz.core.volume import load_nifti

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "v4"))
import crossings as cr

sys.path.pop(0)

ZERO = np.zeros(3)
MAX_MM = 2.0
MIN_LINES = 8
MIN_PLANES = 2
GAIN = 0.01
FRACTION = 0.60
EDGE_GAIN = 0.005
MIN_VOLUME = 0.35


def translated(matrix, shift):
    """Move B in reference LPS. For each x read the original B at M(x - shift)."""
    trial = np.array(matrix, dtype=float, copy=True)
    trial[:3, 3] -= trial[:3, :3] @ shift
    return trial


def grid(centres, step):
    proposals = {tuple(ZERO)}
    for centre in centres:
        for v in product((-step, 0, step), repeat=3):
            shift = centre + v
            if np.linalg.norm(shift) <= MAX_MM:
                proposals.add(tuple(shift))
    return np.array(sorted(proposals, key=lambda v: (np.linalg.norm(v), v)))


def _block(a, b, axis, pairs, shifts, span_a, edges):
    """Recompute the intersection for each proposal, retaining identical support."""
    offsets = np.arange(-cr.RADIUS_MM, cr.RADIUS_MM + cr.STEP_MM / 2, cr.STEP_MM)
    common = np.ones((len(pairs), len(offsets)), dtype=bool)
    left, right = [], []
    for q in shifts:
        centres = cr.line_centres(a, b, pairs, q)
        qa, va = cr._coordinates(a, centres, axis, offsets)
        qb, vb = cr._coordinates(b, centres - q, axis, offsets)
        common &= va & vb
        left.append(cr._read(a, qa, pairs[:, 0]))
        right.append(cr._read(b, qb, pairs[:, 1]))
    keep = (common.sum(1) - 1) * cr.STEP_MM >= cr.MIN_SPAN_MM
    if not keep.any():
        return None
    common = common[keep]
    ai, ad, ag = cr._filter(np.stack(left)[:, keep], common, span_a)
    bi, bd, bg = cr._filter(np.stack(right)[:, keep], common, b.span)
    if edges:
        # Compare edge strength even for reversed contrast. Exclude both endpoints.
        ad, bd = (np.abs(np.gradient(x, axis=2)) for x in (ai, bi))
        common[:, 1:-1] &= common[:, 2:] & common[:, :-2]
        common[:, [0, -1]] = False
    scores = cr._correlation(ad, bd, common)
    ok = (ag & bg & np.isfinite(scores)).all(0)
    return pairs[keep][ok], scores[:, ok]


def measure(a, b, planes, shifts, *, edges=False):
    """A split specifies complete anchor planes. Candidate 0 is always the original."""
    angle, axis = cr.direction(a, b)
    evidence = {
        "metric": "edge_ncc" if edges else "detail_ncc",
        "angle_deg": angle,
        "anchor_indices": planes.tolist(),
        "possible_lines": len(planes) * b.volume.shape[2],
        "lines": 0,
    }
    if axis is None:
        return {**evidence, "status": "near_parallel"}
    if len(planes) < MIN_PLANES:
        return {**evidence, "status": "too_few_planes"}
    span_a = float(np.ptp(np.percentile(a.volume.data[:, :, planes], [1, 99])))
    pairs = np.array(list(product(planes, range(b.volume.shape[2]))))
    blocks = []
    for i in range(0, len(pairs), 32):
        block = _block(a, b, axis, pairs[i : i + 32], shifts, span_a, edges)
        if block is not None:
            blocks.append(block)
    if not blocks:
        return {**evidence, "status": "no_common_span"}
    ids = np.concatenate([p for p, _ in blocks])
    scores = np.hstack([s for _, s in blocks])
    count = [len(np.unique(ids[:, i])) for i in (0, 1)]
    evidence.update(lines=len(ids), anchor_planes=count[0], target_planes=count[1])
    if len(ids) < MIN_LINES or min(count) < MIN_PLANES:
        return {**evidence, "status": "insufficient_support"}
    trials = []
    for q, s in zip(shifts, scores, strict=True):
        diff = s - scores[0]
        trials.append(
            {
                "shift_base_mm": q.tolist(),
                "median_ncc": float(np.median(s)),
                "gain": float(np.median(diff)),
                "fraction_improved": float(np.mean(diff > 0)),
            }
        )
    return {**evidence, "status": "evaluated", "trials": trials}


def _supported(result, index, threshold=GAIN):
    trial = result["trials"][index]
    baseline = result["trials"][0]
    return (
        trial["gain"] >= threshold
        and trial["fraction_improved"] >= FRACTION
        and trial["median_ncc"] > max(0, baseline["median_ncc"])
    )


def _third(a, b, others, shift):
    checks = {}
    for name, other in others.items():
        # The third direction must add geometric information.
        normals = np.stack([s.to_index[2, :3] for s in (a, b, other)])
        diversity = abs(float(np.linalg.det(normals / np.linalg.norm(normals, axis=1)[:, None])))
        if diversity < MIN_VOLUME:
            result = {"status": "dependent_normals"}
        else:
            result = measure(other, b, np.arange(other.volume.shape[2]), [ZERO, shift], edges=True)
        checks[name] = {**result, "normal_volume": diversity}
    usable = [check for check in checks.values() if check["status"] == "evaluated"]
    support = sum(_supported(check, 1, EDGE_GAIN) for check in usable)
    conflict = any(check["trials"][1]["gain"] <= -EDGE_GAIN for check in usable)
    if not usable:
        status = "unavailable"
    elif conflict:
        status = "conflict"
    elif 2 * support > len(usable):
        status = "confirmed"
    else:
        status = "inconclusive"
    return {"status": status, "checks": checks}


def propose(a, b, others):
    """Search on even anchor planes. Freeze a single proposal before either check."""
    row = {
        "recommended": False,
        "shift_base_mm": None,
        "candidate_matrix": None,
        "training": [],
        "validation": None,
        "confirmation": None,
    }
    planes = np.arange(a.volume.shape[2])
    centres = [ZERO]
    for step in (1.0, 0.5):
        shifts = grid(centres, step)
        training = measure(a, b, planes[::2], shifts)
        row["training"].append(training)
        if training["status"] != "evaluated":
            return {**row, "reason": "training_" + training["status"]}
        ranked = sorted(range(len(shifts)), key=lambda i: -training["trials"][i]["gain"])
        best = ranked[0]
        training["selected"] = best
        shift = shifts[best]
        # One local optimum can mask a better diagonal translation on the finer grid.
        centres = shifts[ranked[:2]]
    if not best:
        return {**row, "reason": "original_best"}
    row.update(shift_base_mm=shift.tolist(), candidate_matrix=translated(b.matrix, shift).tolist())
    validation = measure(a, b, planes[1::2], [ZERO, shift])
    row["validation"] = validation
    row["confirmation"] = _third(a, b, others, shift)
    if not _supported(training, best):
        return {**row, "reason": "weak_training_gain"}
    if validation["status"] != "evaluated" or not _supported(validation, 1):
        return {**row, "reason": "validation_failed"}
    if row["confirmation"]["status"] != "confirmed":
        return {**row, "reason": "third_" + row["confirmation"]["status"]}
    return {**row, "recommended": True, "reason": "confirmed"}


def run(base: Path, axial_fit: Path, out: Path):
    paths = [folder / "registration.json" for folder in (base, axial_fit)]
    reg, fit = (json.loads(path.read_text()) for path in paths)
    for filename in ("source.nii.gz", "native.nii.gz"):
        if not (
            reg["inputs"][filename]
            == fit["inputs"][filename]
            == sha256_file(base / filename)
            == sha256_file(axial_fit / filename)
        ):
            raise ValueError("Base and axial folders do not share inputs")
    report = {
        "registration_sha256": dict(
            zip(("base", "axial_fit"), map(sha256_file, paths), strict=True)
        ),
        "input_sha256": {},
        "direction": "Reference LPS mm to image LPS mm. Candidate M @ Translation(-shift_base_mm).",
        "parameters": {
            "max_norm_mm": MAX_MM,
            "min_lines": MIN_LINES,
            "min_planes": MIN_PLANES,
            "min_gain": GAIN,
            "min_fraction": FRACTION,
            "min_edge_gain": EDGE_GAIN,
            "min_normal_volume": MIN_VOLUME,
        },
        "series": {},
    }
    fits = sorted(k for k in fit["series"] if re.fullmatch(r"fit[0-9]+", k))
    stacks = {}
    for name in ["source", "t1", "cross", *fits]:
        folder, meta = (axial_fit, fit) if name in fits else (base, reg)
        info = meta["series"].get(name, {})
        if name == "source":
            info = {"accepted": True, "matrix": np.eye(4).tolist()}
        eligible = info.get("accepted") is True and info.get("matrix") is not None
        row = report["series"][name] = {
            "eligible": eligible,
            "matrix": info.get("matrix"),
            "recommended": False,
            "candidate_matrix": None,
            "shift_base_mm": None,
            "training": [],
            "validation": None,
            "confirmation": None,
            "reason": "fixed_anchor" if eligible else ("rejected" if info else "missing"),
        }
        if not eligible:
            continue
        path = folder / (name + ".nii.gz")
        digest = sha256_file(path)
        if digest != meta["inputs"][path.name]:
            raise ValueError("Input changed after registration")
        report["input_sha256"][name] = digest
        stacks[name] = cr.prepared(load_nifti(path), row["matrix"])
    for name in ["cross", *fits]:
        row = report["series"][name]
        anchor = "source" if name == "cross" else "t1"
        row["anchor"] = anchor
        if name in stacks:
            if anchor not in stacks:
                row["reason"] = "missing_anchor"
            else:
                others = fits if name == "cross" else ["cross"]
                checks = {k: stacks[k] for k in others if k in stacks}
                row.update(propose(stacks[anchor], stacks[name], checks))
        print(name, row["reason"], row["shift_base_mm"], flush=True)
    out.mkdir(parents=True, exist_ok=True)
    path = out / "pose.json"
    path.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    write_sidecar(path)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("base", "axial_fit", "out"):
        parser.add_argument(key, type=Path)
    run(**vars(parser.parse_args()))
