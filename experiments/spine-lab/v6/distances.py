"""Measure geometric changes between two mesh archives in the same LPS mm frame."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

from trasluz.core.hashing import verify_sidecar, write_sidecar
from trasluz.mesh.distance import distance_to_surface, surface_samples, weighted_percentile
from trasluz.mesh.surface import TriangleMesh, mesh_stats

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from surface import read

TOLERANCES = (0.1, 0.25, 0.5, 1.0)
MAX_SIDE = 1.0
ROUNDING_MM = 1e-9
MAX_SAMPLES = 4_000_000


def _check(mesh: TriangleMesh, step: float) -> bool:
    """Reject unmeasurable surfaces and cap the project sampler's subdivision work."""
    areas = np.linalg.norm(mesh.area_vectors(), axis=1)
    if not len(areas) or not np.isfinite(areas).all() or (areas <= 0).any():
        raise ValueError("Empty or degenerate surface")
    if len(np.unique(mesh.triangles)) != len(mesh.points):
        raise ValueError("Unreferenced vertex")
    corners = mesh.points[mesh.triangles]
    sizes = np.linalg.norm(corners - np.roll(corners, -1, axis=1), axis=2).max(1)
    n = np.ceil(sizes / step)
    # Per subdivided face the sampler generates n² centroids and a triangular grid.
    extra = n[n > 1]
    count = (
        len(mesh.points) + len(n) - len(extra) + np.sum(extra**2 + (extra + 1) * (extra + 2) / 2)
    )
    if count > MAX_SAMPLES or n.max() > 256:
        raise ValueError("Sampling budget exceeded. Check millimetre units or increase --step-mm")
    return mesh_stats(mesh).watertight


def _direction(source: TriangleMesh, target: TriangleMesh, step: float):
    points, area = surface_samples(source, step)
    dist = distance_to_surface(points, target)
    if not np.isfinite(dist).all():
        raise ValueError("Non-finite distance")
    # The shared sampler starts with source vertices, including zero-weight ones
    # when subdivision has already assigned their area to duplicate corners.
    vertices = dist[: len(source.points)]
    if not np.array_equal(points[: len(source.points)], source.points):
        raise ValueError("Unexpected quadrature order")
    naive = cKDTree(target.points).query(source.points)[0]
    total = float(area.sum())
    return {
        "mean_mm": float(np.average(dist, weights=area)),
        "p95_mm": weighted_percentile(dist, area, 95),
        "max_mm": float(dist.max()),
        "area_mm2": total,
        "coverage": {
            f"{t:g}": float(area[dist <= t + ROUNDING_MM].sum() / total) for t in TOLERANCES
        },
        "nearest_vertex_p95_mm": float(np.quantile(naive, 0.95, method="inverted_cdf")),
        "nearest_vertex_max_mm": float(naive.max()),
    }, vertices.astype("<f4")


def compare(old: TriangleMesh, new: TriangleMesh, step: float = MAX_SIDE, *, partial=False):
    """Sample both sources, query exact closest points on target triangles."""
    if not np.isfinite(step) or step <= 0:
        raise ValueError("Expected a positive finite sampling step")
    closed_old, closed_new = _check(old, step), _check(new, step)
    a, _ = _direction(old, new, step)
    b, field = _direction(new, old, step)
    total = a["area_mm2"] + b["area_mm2"]
    largest = max(a["max_mm"], b["max_mm"])
    # Convexity of barycentric interpolation bounds the distance to the corresponding
    # point on an identically indexed face at every location, even between samples.
    same = np.array_equal(old.triangles, new.triangles)
    bound = float(np.linalg.norm(new.points - old.points, axis=1).max()) if same else None
    if bound is not None and largest > bound + 1e-6:
        raise ValueError("Distance exceeds the corresponding-vertex bound")
    return {
        "old_to_new": a,
        "new_to_old": b,
        "hd95_mm": max(a["p95_mm"], b["p95_mm"]),
        "max_mm": largest,
        "correspondence_bound_mm": bound,
        "nearest_vertex_hd95_mm": max(a["nearest_vertex_p95_mm"], b["nearest_vertex_p95_mm"]),
        "nearest_vertex_max_mm": max(a["nearest_vertex_max_mm"], b["nearest_vertex_max_mm"]),
        "surface_dice": {
            key: sum(row["area_mm2"] * row["coverage"][key] for row in [a, b]) / total
            for key in a["coverage"]
        },
        "partial_warning": bool(partial or not closed_old or not closed_new),
        "watertight": {"old": closed_old, "new": closed_new},
    }, field


def _save_json(path, data):
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
    write_sidecar(path)


def run(old_path: Path, new_path: Path, out: Path, step: float = MAX_SIDE, partial=()):
    """Compare exactly matching part names. Missing pieces remain unscored."""
    inputs = {"old": verify_sidecar(old_path), "new": verify_sidecar(new_path)}
    old, new = read(old_path), read(new_path)
    matched = sorted(old.keys() & new.keys())
    if not matched or set(partial) - set(matched):
        raise ValueError("No common parts or unrecognised partial label")
    if any(k in {"file", "allow_pickle"} or "/" in k or "\\" in k or not k for k in matched):
        raise ValueError("Unsafe field name")
    out.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = out / "distances.npz"
    if target.resolve() in (old_path.resolve(), new_path.resolve()):
        raise ValueError("Output would replace an input")
    parts = {}
    fields = {}
    for key in matched:
        parts[key], fields[key] = compare(old[key], new[key], step, partial=key in partial)
    np.savez_compressed(target, **fields)
    report = {
        "inputs": inputs,
        "field_sha256": write_sidecar(target),
        "field": "new vertices to nearest old triangle, unsigned millimetres",
        "step_mm": step,
        "coverage_rounding_mm": ROUNDING_MM,
        "tolerances_mm": TOLERANCES,
        "old_only": sorted(old.keys() - new.keys()),
        "new_only": sorted(new.keys() - old.keys()),
        "parts": parts,
    }
    _save_json(out / "distances.json", report)
    return report


def _plane(n, extent=8.0, z=0.0):
    x, y = np.meshgrid(np.linspace(0, extent, n + 1), np.linspace(0, extent, n + 1))
    pts = np.stack([x.ravel(), y.ravel(), np.full(x.size, z)], axis=1)
    a = np.arange(x.size).reshape(x.shape)[:-1, :-1].ravel()
    corners = np.stack([a, a + 1, a + n + 2, a + n + 1], axis=1)
    return TriangleMesh(pts, np.vstack([corners[:, [0, 1, 2]], corners[:, [0, 2, 3]]]))


def controls(out, step=MAX_SIDE):
    """Only generated coordinates. No study is read."""
    coarse = _plane(1)
    fine = _plane(8)
    crop = _plane(8)
    crop.points[:, 0] *= 0.5
    large = _plane(20, 20.0)
    bump = _plane(20, 20.0)
    bump.points[len(bump.points) // 2, 2] = 1.5
    tests = {
        "remesh": (coarse, fine),
        "remesh_offset": (coarse, _plane(8, z=0.4)),
        "half_field": (fine, crop),
        "local_bump": (large, bump),
    }
    results = {name: compare(a, b, step)[0] for name, (a, b) in tests.items()}
    out.mkdir(mode=0o700, parents=True, exist_ok=True)
    _save_json(out / "distance_controls.json", {"step_mm": step, "controls": results})
    return results


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("paths", type=Path, nargs="*", metavar="PATH")
    p.add_argument("--controls", type=Path, metavar="OUT")
    p.add_argument("--step-mm", type=float, default=MAX_SIDE)
    p.add_argument("--partial", action="append", default=[], metavar="PART")
    args = p.parse_args()
    if args.controls and not args.paths and not args.partial:
        records = controls(args.controls, args.step_mm)
    elif len(args.paths) == 3 and not args.controls:
        records = run(*args.paths, args.step_mm, args.partial)["parts"]
    else:
        p.error("Provide OLD_NPZ NEW_NPZ OUT or --controls OUT")
    print("Compared", len(records), "surface pairs")
