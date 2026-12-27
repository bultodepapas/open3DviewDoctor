"""Reprojection-driven residual correction and bounded secondary passes."""

import json
import sys
from pathlib import Path

import numpy as np
from forward import project
from scipy.ndimage import map_coordinates

from trasluz.core.hashing import verify_sidecar
from trasluz.verify.image_edges import blur

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from round3_fit import deform, dump, geometry, input_view, sections
from score import geometry as mask_stats
from surface import group, read, save, transform
from witness import evaluate

from trasluz.core.volume import load_nifti


def registered(folder, names):
    reg = json.loads((folder / "registration.json").read_text())
    for name in names:
        if name == "source" or reg["series"][name]["accepted"]:
            yield (name, *input_view(folder, reg, name))


def fit_views(base, axial):
    yield from registered(base, ["source", "cross"])
    yield from registered(
        axial,
        sorted(
            k
            for k in json.loads((axial / "registration.json").read_text())["series"]
            if k.startswith("fit")
        ),
    )


def profile(volume, xyz, normal, offsets, spacing):
    ij = xyz[:, None, :2] + offsets[None, :, None] * normal[:, None, :] / spacing[:2]
    k = np.broadcast_to(xyz[:, None, 2], ij.shape[:2])
    return map_coordinates(volume, (*ij.transpose(2, 0, 1), k), order=1, cval=np.nan)


def residual(simulated, observed, xyz, normal, spacing):
    """Signed shift of the finite-slice gradient template. Contrast may reverse."""
    # Both arrays are sampled on the acquired plane only. No through-plane intensity mixing.
    offsets = np.arange(-12, 13) * 0.2
    h = profile(simulated, xyz, normal, offsets[5:-5], spacing)
    outer = profile(observed, xyz, normal, offsets, spacing)
    valid = np.isfinite(h).all(1) & np.isfinite(outer).all(1)
    a = np.nan_to_num(np.diff(h, axis=1)).astype(float)
    b = np.nan_to_num(np.diff(outer, axis=1)).astype(float)
    gain = np.linalg.norm(a, axis=1)
    a /= np.maximum(gain[:, None], 1e-8)
    windows = np.lib.stride_tricks.sliding_window_view(b, a.shape[1], axis=1)
    strength = np.linalg.norm(windows, axis=2)
    correlation = np.einsum("ijk,ik->ij", windows, a) / np.maximum(strength, 1e-8)
    score = np.abs(correlation) * np.exp(-0.5 * (np.arange(-5, 6) * 0.2 / 1.05) ** 2)
    best = score.argmax(1)
    ids = np.arange(len(best))
    j = best.clip(1, 9)
    left, peak, right = [score[ids, j + x] for x in [-1, 0, 1]]
    sub = 0.5 * (right - left) / np.maximum(2 * peak - left - right, 1e-9)
    d = 0.2 * (j - 5 + np.clip(sub, -0.5, 0.5))
    q = strength[ids, j]
    confidence = (valid & (best > 0) & (best < 10) & (gain > 0.09)) * np.clip(
        (peak - 0.46) / 0.42, 0, 1
    ) ** 2
    confidence *= np.clip(q / max(np.percentile(q, 65), 1e-6), 0, 1)
    # A thick, tilted surface can give a shallow ramp with no locatable peak.
    confidence *= np.clip((gain - 0.09) / 0.24, 0, 1)
    return d, confidence


def constraints(meshes, views, slabs, mode):
    rows = []
    stats = {}
    for name, image, matrix in views:
        source = blur(image)
        reverse = np.linalg.inv(matrix)
        stats[name] = {}
        base_weight = 1.35 if name.startswith("fit") else 0.65 if name == "cross" else 1.0
        for key, mesh in meshes.items():
            cuts = list(sections(mesh, image, matrix))
            if not cuts:
                continue
            xyz, n, normal, projection, length = map(np.concatenate, zip(*cuts, strict=True))
            thickness = 0.0 if mode == "plane" else slabs[name]["thickness_mm"]
            img = project(
                mesh,
                image,
                matrix,
                thickness,
                profile="gaussian" if mode == "gauss" else "box",
                sigma_mm=float(np.mean(image.spacing[:2])),
            )
            d, weights = residual(img, source.data, xyz, normal, image.spacing)
            use = weights > 0.08
            if not use.any():
                continue
            # Dampen changes to the discs, where development indicated ambiguous signals.
            factor = base_weight * {"discs": 0.45, "spinal": 0.7}.get(group(key), 1.0)
            stats[name][key] = {
                "used": int(use.sum()),
                "mean_abs_mm": float(np.average(abs(d[use]), weights=weights[use] * length[use])),
            }
            pts = transform(reverse, image.index_to_patient(xyz[use]))
            rows.append(
                np.column_stack(
                    [pts, n[use], d[use] * projection[use], weights[use] * length[use] * factor]
                )
            )
    if not rows:
        raise ValueError("No reliable profiles")
    return np.vstack(rows), stats


def trial(base, axial, out, mode):
    verify_sidecar(out / "previous.npz")
    verify_sidecar(out / "acquisition.json")
    slabs = json.loads((out / "acquisition.json").read_text())
    previous = read(out / "previous.npz")
    views = list(fit_views(base, axial))
    source = views[0][1]
    meshes = previous
    steps = [0.24] if mode != "box" else [0.24, 0.15, 0.09]
    for i, limit in enumerate(steps, 1):
        tag = f"{mode}{i}"
        rows, stats = constraints(meshes, views, slabs, mode)
        print(tag, len(rows), flush=True)
        recipe = {"grid": 3.0, "spring": 0.18, "tether": 0.16, "limit": limit}
        new, _weights = deform(meshes, rows, recipe, mode="strict")
        info = geometry(previous, new)
        step = geometry(meshes, new)
        if (
            not step["passed"]
            or not info["passed"]
            or step["max_mm"] > limit + 0.0001
            or info["max_mm"] > 0.481
        ):
            raise ValueError("Cumulative geometry check failed")
        save(out / (tag + ".npz"), new, source)
        dump(
            out / (tag + ".json"),
            {"observations": stats, "cumulative": info, "increment": step, "recipe": recipe},
        )
        print(tag, info, flush=True)
        meshes = new


def select_table(base, out):
    tags = ["previous", "plane1", "gauss1", "box1", "box2", "box3"]
    _, vol, matrix = next(registered(base, ["t1"]))
    targets = load_nifti(base / "native.nii.gz")
    full = {}
    table = {}
    for tag in tags:
        path = out / (tag + ".npz")
        verify_sidecar(path)
        model = read(path)
        scores, conflicts = mask_stats(model, targets)
        results = [evaluate(model, vol, matrix, seed=seed) for seed in [321, 719, 1123]]
        full[tag] = {"t1": results, "geometry": scores}
        table[tag] = {
            "dice": float(np.mean([v["dice"] for v in scores.values()])),
            "conflicts": conflicts,
            "max_move_mm": 0
            if tag == "previous"
            else json.loads((out / (tag + ".json")).read_text())["cumulative"]["max_mm"],
            "closed": all(
                s["closed"] and s["positive"] and s["components"] == 1 for s in scores.values()
            ),
        }
    keys = sorted(
        set.intersection(
            *[{k for k, s in row.items() if s} for case in full.values() for row in case["t1"]]
        )
    )
    if not keys:
        raise ValueError("No common coverage")
    for tag, record in table.items():
        data = full[tag]["t1"]
        for field in ["on_edge", "displaced"]:
            record[field] = float(np.mean([row[k][field] for row in data for k in keys]))
        record["difference"] = record["on_edge"] - record["displaced"]
        record["eligible"] = (
            record["conflicts"] == 0
            and record["closed"]
            and record["dice"] >= table["previous"]["dice"] - 0.012
        )
        print(tag, record, flush=True)
    dump(out / "development.json", table)
    dump(out / "development_full.json", full)


if __name__ == "__main__":
    if sys.argv[1] == "score":
        select_table(*map(Path, sys.argv[2:]))
    else:
        trial(*map(Path, sys.argv[2:]), sys.argv[1])
