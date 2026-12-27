"""Compare bounded uniform and edge-aware mesh smoothing. No scan required for the controls."""

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from scipy.spatial import ConvexHull

from trasluz.core.hashing import sidecar_path, verify_sidecar, write_sidecar
from trasluz.mesh.surface import TriangleMesh, mesh_stats, signed_volume_mm3

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from surface import adjacency, read

LIMIT_MM = 0.18
UNIFORM = {"method": "uniform", "passes": 2, "rate": 0.38}
FEATURE = {"method": "feature", "pairs": 4, "rate": 0.54, "height_mm": 0.55, "angle_deg": 24.0}


def rowdot(a, b):
    return np.einsum("ij,ij->i", a, b)


def normal_roughness(mesh):
    """RMS normal residual from the one-ring centroid. Sensitive to tessellation density."""
    x = mesh.points
    height = rowdot(adjacency(mesh) @ x - x, mesh.point_normals())
    return float(np.sqrt(np.mean(height**2)))


def edge_weights(mesh, g, n, height_mm, angle_deg):
    """Restrict support to graph neighbours, using the input geometry throughout the passes."""
    i = np.repeat(np.arange(len(n)), np.diff(g.indptr))
    j = g.indices
    height = rowdot(mesh.points[j] - mesh.points[i], n[i])
    angle = np.maximum(0.0, 1.0 - rowdot(n[i], n[j]))
    weight = np.exp(
        -0.5 * ((height / height_mm) ** 2 + angle / (1 - np.cos(np.radians(angle_deg))))
    )
    g.data *= weight
    total = np.asarray(g.sum(axis=1)).ravel()
    # Do not renormalize almost-vanished weights into a strong pull across a sharp crease.
    g.data /= np.maximum(0.35, total[i])
    return g


def propose(mesh, method, rate, passes=None, pairs=None, height_mm=None, angle_deg=None):
    x = mesh.points.copy()
    g = adjacency(mesh)
    if method == "uniform":
        for _ in range(passes):
            x += rate * (g @ x - x)
    elif method == "feature":
        n = mesh.point_normals()
        w = edge_weights(mesh, g, n, height_mm, angle_deg)
        total = np.asarray(w.sum(axis=1))
        for _ in range(pairs):
            for gain in (rate, -rate):
                # A frozen normal suppresses lateral vertex drift. Equal opposite steps
                # attenuate short wavelengths more strongly than low frequencies.
                x += gain * rowdot(w @ x - total * x, n)[:, None] * n
    else:
        raise ValueError("Unknown method")
    return x - mesh.points


def candidate(mesh, recipe):
    """Back off the complete motion when any original triangle risks folding."""
    info = mesh_stats(mesh)
    if not info.watertight or info.signed_volume_mm3 <= 0:
        raise ValueError("Expected a watertight outward-oriented surface")
    before = mesh.area_vectors()
    old = rowdot(before, before)
    if np.any(old <= 1e-20):
        raise ValueError("Degenerate input triangle")
    delta = propose(mesh, **recipe)
    # Account for float32 round-off in the file, not just the float64 solve.
    margin = float(np.max(abs(mesh.points)) + 1) * 3e-7
    if margin >= LIMIT_MM:
        raise ValueError("Float32 precision insufficient at this origin")
    delta /= np.maximum(1, np.linalg.norm(delta, axis=1) / (LIMIT_MM - margin))[:, None]
    for attempt in range(9):
        x = (mesh.points + delta * (0.5**attempt)).astype("<f4")
        trial = TriangleMesh(x, mesh.triangles)
        projected = rowdot(before, trial.area_vectors()) / old
        motion = np.linalg.norm(trial.points - mesh.points, axis=1)
        if projected.min() < 0.25 or motion.max() > LIMIT_MM:
            continue
        volume = signed_volume_mm3(trial)
        if volume <= 0:
            continue
        return trial, {
            "backoffs": attempt,
            "max_mm": float(motion.max()),
            "p95_mm": float(np.percentile(motion, 95)),
            "mean_mm": float(motion.mean()),
            "volume_change_pct": 100 * (volume / info.signed_volume_mm3 - 1),
            "min_projected_area_ratio": float(projected.min()),
            "roughness_mm": normal_roughness(trial),
        }
    raise ValueError("Failed area, orientation, precision or movement guard after eight halvings")


def shape_radius(unit, width):
    """Radial distance to a smooth ellipsoid bearing a local prominence near +Z."""
    body = 1 / np.linalg.norm(unit / [10, 8, 6], axis=1)
    return body + 1.2 * np.exp(-(1 - unit[:, 2]) / width**2)


def phantom(count, width, axis, phase, step):
    """Fibonacci sampled star-shaped mesh with an imposed slice quantization error."""
    k = np.arange(count)
    z = 1 - 2 * (k + 0.5) / count
    theta = k * np.pi * (3 - np.sqrt(5))
    r = np.sqrt(1 - z**2)
    unit = np.stack((r * np.cos(theta), r * np.sin(theta), z), axis=1)
    faces = ConvexHull(unit).simplices.copy()
    a, b, c = unit[faces.T]
    reverse = rowdot(a, np.cross(b - a, c - a)) < 0
    faces[reverse] = faces[reverse, ::-1]
    pts = unit * shape_radius(unit, width)[:, None]
    truth = TriangleMesh(pts, faces)
    if not step:
        return truth, truth
    axis = np.asarray(axis) / np.linalg.norm(axis)
    along = (pts @ axis) / step + phase
    offset = step * (np.rint(along) - along)
    normals = truth.point_normals()
    # Retain the normal component of a quantized plane shift. This introduces terraces
    # without merging vertices or changing triangle connectivity.
    shifted = pts + normals * ((normals @ axis) * offset)[:, None]
    return truth, TriangleMesh(shifted, faces)


def residual(mesh, truth, width):
    """Exact radial error at each candidate direction, allowing vertices to slide."""
    radius = np.linalg.norm(mesh.points, axis=1)
    unit = mesh.points / radius[:, None]
    error = radius - shape_radius(unit, width)
    near = unit[:, 2] > np.cos(width)
    if not near.any():
        raise ValueError("No samples on the prominence")
    return {
        "rms_mm": float(np.sqrt(np.mean(error**2))),
        "peak_rms_mm": float(np.sqrt(np.mean(error[near] ** 2))),
        "peak_bias_mm": float(np.mean(error[near])),
        "volume_error_pct": float(
            100 * abs(signed_volume_mm3(mesh) / signed_volume_mm3(truth) - 1)
        ),
    }


def controls(recipes, audit=False):
    rows = []
    if audit:
        count, width, step = 5600, 0.105, 0.42
        axes = [(1, 0.25, 0.6), (0.4, -0.3, 1)]
        phases = [0.12, 0.43, 0.76]
    else:
        count, width, step = 4100, 0.15, 0.34
        axes = [(1, 0, 0), (0, 0, 1)]
        phases = [0, 0.33, 0.66]
    for a, axis in enumerate(axes):
        for phase in phases:
            truth, start = phantom(count, width, axis, phase, step)
            methods = {
                "unchanged": start,
                **{name: candidate(start, recipe)[0] for name, recipe in recipes.items()},
            }
            rows.append(
                {
                    "axis": a,
                    "phase": phase,
                    "scores": {k: residual(v, truth, width) for k, v in methods.items()},
                }
            )
    mean = {
        k: {m: float(np.mean([row["scores"][k][m] for row in rows])) for m in result}
        for k, result in rows[0]["scores"].items()
    }
    clean = {"unchanged": truth, **{k: candidate(truth, v)[0] for k, v in recipes.items()}}
    return {
        "count": count,
        "width": width,
        "pitch_mm": step,
        "axes": axes,
        "mean": mean,
        "cases": rows,
        "clean": {k: residual(v, truth, width) for k, v in clean.items()},
    }


def sweep():
    """Development data and objective only. The audit set plays no role in ranking."""
    recipes = {
        f"{p}_{h}": {**FEATURE, "pairs": p, "height_mm": h}
        for p in (2, 3, 4, 6)
        for h in (0.20, 0.30, 0.55)
    }
    result = controls(recipes)
    objective = {
        k: v["rms_mm"] + 0.5 * (v["peak_rms_mm"] + result["clean"][k]["peak_rms_mm"])
        for k, v in result["mean"].items()
        if k in recipes
    }
    return {"score_mm": objective, "best": recipes[min(objective, key=objective.get)]}


def run(source, out):
    digest = verify_sidecar(source)
    meshes = read(source)
    if not meshes:
        raise ValueError("No meshes")
    out.mkdir(mode=0o700, parents=True, exist_ok=True)
    report = out / "fairing.json"
    recipes = {"uniform": UNIFORM, "feature": FEATURE}
    files = {k: out / f"fair_{k}.npz" for k in recipes}
    for path in [report, *files.values()]:
        for f in (path, sidecar_path(path)):
            if f.exists() or f.is_symlink():
                raise FileExistsError(f)
    result = {
        "input_sha256": digest,
        "limit_mm": LIMIT_MM,
        "recipes": recipes,
        "tuning": sweep(),
        "control": controls(recipes, True),
        "models": {},
        "failures": [],
        "scope": "Experimental meshes. Test intersections, projection, mask retention and independent image evidence before use.",
    }
    result["baseline_roughness_mm"] = {k: normal_roughness(m) for k, m in meshes.items()}
    for name, recipe in recipes.items():
        blob = {}
        record = {"pieces": {}}
        result["models"][name] = record
        for key, mesh in meshes.items():
            try:
                trial, stats = candidate(mesh, recipe)
            except ValueError as e:
                result["failures"].append({"method": name, "piece": key, "reason": str(e)})
                continue
            record["pieces"][key] = stats
            blob[key + "__v"] = trial.points.astype("<f4")
            blob[key + "__f"] = trial.triangles.astype("<i4")
        if len(blob) == 2 * len(meshes):
            with files[name].open("xb") as stream:
                np.savez_compressed(stream, **blob)
            record["sha256"] = write_sidecar(files[name])
    with report.open("x") as stream:
        json.dump(result, stream, allow_nan=False, indent=2)
    write_sidecar(report)
    if result["failures"]:
        raise ValueError("Failed geometry checks. Inspect fairing.json")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    summary = run(args.source, args.out)
    print("Fairing candidates saved", len(summary["models"]))
