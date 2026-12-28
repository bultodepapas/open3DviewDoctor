"""Audit one simultaneously visible mesh inventory in patient LPS millimetres.

Run with a main mesh directory or a lab NPZ and repeat --open for each sheet.
Pass --save FILE to keep the check and its digest in a private directory.
Use "make TAG" to check all staged views together. A trusted previous check
with a SHA-256 sidecar can be reused via --seed PATH for unchanged surfaces.
The report on stdout is private. A failed geometry check exits with status 2.
"""

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import sys
from pathlib import Path

import numpy as np
from vtkmodules.vtkCommonTransforms import vtkTransform
from vtkmodules.vtkFiltersModeling import vtkCollisionDetectionFilter

from trasluz.core.hashing import verify_sidecar, write_sidecar
from trasluz.mesh import TriangleMesh, load_mesh_set, mesh_stats, to_polydata
from trasluz.mesh.contact import TOLERANCE_MM, _against, contact, self_crossings
from trasluz.mesh.distance import signed_distance_to_surface

# Keep small results across repeated views, keyed by actual contents including topology.
_cache = {}
METHOD = "contacts14-v1"


def _memo(key, compute, *args):
    if key not in _cache:
        if len(_cache) >= 4096:
            _cache.pop(next(iter(_cache)))
        _cache[key] = compute(*args)
    return _cache[key].copy()


def _identity(mesh, sheet):
    h = hashlib.sha256()
    for a in (mesh.points, mesh.triangles):
        h.update(len(a).to_bytes(8, "little"))
        h.update(np.ascontiguousarray(a))
    return h.hexdigest(), sheet


def _self(mesh: TriangleMesh, chunk=40000) -> int:
    # Bound peak spatial index size on dense models. A triangle straddling
    # the split goes to both children. Touching boxes must also stay paired.
    xyz = mesh.points[mesh.triangles]
    lo, hi = xyz.min(1), xyz.max(1)
    collisions = set()

    def visit(ids):
        if len(ids) > chunk:
            axis = np.ptp(xyz[ids].reshape(-1, 3), axis=0).argmax()
            mid = np.median((lo[ids, axis] + hi[ids, axis]) / 2)
            a, b = ids[lo[ids, axis] <= mid], ids[hi[ids, axis] >= mid]
            if max(len(a), len(b)) < 0.95 * len(ids):
                visit(a)
                visit(b)
                return
        pairs = self_crossings(TriangleMesh(mesh.points, mesh.triangles[ids]))
        collisions.update(map(tuple, ids[pairs]))

    visit(np.arange(len(mesh.triangles)))
    return len(collisions)


def _surface(m, sheet):
    s = mesh_stats(m)
    degenerate = int((np.linalg.norm(m.area_vectors(), axis=1) <= 1e-12).sum())
    valid = bool(len(m.triangles) and not degenerate and not s.crowded_edges)
    valid &= (s.open_edges > 0) if sheet else (s.watertight and s.signed_volume_mm3 > 0)
    return {
        "triangles": len(m.triangles),
        "sheet": sheet,
        "valid": valid,
        "degenerate": degenerate,
        "self_crossings": _self(m) if valid else None,
    }


def _pair(a, b, open_a, open_b):
    if not (open_a or open_b):
        c = contact(a, b)
        return {
            "method": "contact",
            "failed": c.overlap,
            "crossings": c.crossings,
            "depth_mm": c.depth_mm,
            "contained": c.first_inside_second + c.second_inside_first,
            "sampled_gap_mm": c.gap_mm,
        }

    # VTK's oriented bounding boxes also work on partial surfaces. Treat
    # sheet contact conservatively. A sheet has no signed interior.
    detector = vtkCollisionDetectionFilter()
    for i, mesh in enumerate((a, b)):
        detector.SetInputData(i, to_polydata(mesh))
        detector.SetTransform(i, vtkTransform())
    detector.SetCollisionModeToFirstContact()
    detector.SetBoxTolerance(0.0003)
    detector.SetCellTolerance(0.0)
    detector.Update()
    touch = detector.GetNumberOfContacts() > 0
    inside = False
    if open_a != open_b:
        sheet, solid = (a, b) if open_a else (b, a)
        p = sheet.points
        p = p[((p >= solid.points.min(0)) & (p <= solid.points.max(0))).all(1)]
        if len(p):
            inside = bool((signed_distance_to_surface(p, solid) < -TOLERANCE_MM).any())
    return {"method": "sheet", "failed": touch or inside, "touched": touch, "inside": inside}


def audit(meshes: dict[str, TriangleMesh], open_keys: set[str]) -> dict:
    """Report failures, conflicting pairs and all narrow-phase checks for one view."""
    if open_keys - meshes.keys():
        raise ValueError("Unknown sheet")
    failures = [] if meshes else ["Empty scene"]
    parts, boxes, ids = {}, {}, {}
    for k, m in sorted(meshes.items()):
        ids[k] = _identity(m, k in open_keys)
        info = _memo(ids[k], _surface, m, k in open_keys)
        parts[k] = dict(sha256=ids[k][0], **info)
        if not info["valid"]:
            failures.append(f"{k} invalid topology or sheet designation")
            continue
        if info["self_crossings"]:
            failures.append(f"{k} self-crossings")
        boxes[k] = m.points.min(0), m.points.max(0)
    checks, pairs = [], []
    for a, b in itertools.combinations(boxes, 2):
        low, high = boxes[a]
        other_low, other_high = boxes[b]
        if np.any((low > other_high) | (other_low > high)):
            continue
        check = _memo((ids[a], ids[b]), _pair, meshes[a], meshes[b], a in open_keys, b in open_keys)
        checks.append(dict(pair=[a, b], **check))
        if check["failed"]:
            failures.append(f"{a} conflicts with {b}")
            pairs.append([a, b])
    return {
        "method": METHOD,
        "failures": failures,
        "pairs": pairs,
        "parts": parts,
        "checks": checks,
        "tolerance_mm": TOLERANCE_MM,
        "passed": not failures,
    }


def seed(path: Path):
    """Reuse local results only for the same ordered geometry and sheet roles."""
    verify_sidecar(path)
    payload = json.loads(path.read_bytes())
    for result in payload.get("states", [payload]):
        # The second pass must be run again even when the original test is cached.
        report = result.get("strict", result)
        if report["method"] != METHOD or report["tolerance_mm"] != TOLERANCE_MM:
            raise ValueError("Contact method changed")
        # A partial pass may contain only new pairs and their input identities.
        ids = {k: tuple(v) for k, v in report.get("ids", {}).items()}
        for k, info in report["parts"].items():
            digest, sheet = info["sha256"], info["sheet"]
            ids[k] = (digest, sheet)
            _cache[ids[k]] = {f: v for f, v in info.items() if f != "sha256"}
        for check in report["checks"]:
            a, b = check["pair"]
            _cache[(ids[a], ids[b])] = {f: v for f, v in check.items() if f != "pair"}


def _dot(a, b):
    return np.einsum("ij,ij->i", a, b)


def _ray(tri, point, direction):
    """Positive ray intersection count, abstaining on edge and grazing hits."""
    a, b, c = tri.transpose(1, 0, 2)
    e1, e2 = b - a, c - a
    normal = np.cross(e1, e2)
    scale = np.linalg.norm(normal, axis=1)
    offset = point - a
    p = np.cross(direction, e2)
    det = _dot(e1, p)
    parallel = np.abs(det) <= 1e-11 * scale
    if np.any(parallel & (np.abs(_dot(normal, offset)) <= 1e-9 * scale)):
        return None
    inverse = 1 / np.where(parallel, 1, det)
    u = _dot(offset, p) * inverse
    q = np.cross(offset, e1)
    v = np.einsum("ij,j->i", q, direction) * inverse
    t = _dot(e2, q) * inverse
    least = np.minimum(np.minimum(u, v), 1 - u - v)
    on = ~parallel & (least >= -1e-9) & (t >= -1e-9)
    if np.any(on & ((least <= 1e-9) | (t <= 1e-9))):
        return None
    return int(on.sum())


def _outside(mesh, point):
    """Cross-check a signed-distance probe using all faces, independently of VTK."""
    tri = mesh.points[mesh.triangles]
    rel = tri - point
    norm = np.linalg.norm(rel, axis=2, keepdims=True)
    if (norm <= 1e-10).any():
        return {"outside": False, "reason": "ambiguous corner"}
    x, y, z = (rel / norm).transpose(1, 0, 2)
    num = _dot(x, np.cross(y, z))
    den = 1 + _dot(x, y) + _dot(y, z) + _dot(z, x)
    winding = float(np.arctan2(num, den).sum() / (2 * np.pi))
    rays = [
        _ray(tri, point, d)
        for d in np.array([[1, 0.382, 0.179], [-0.139, 1, 0.522], [0.259, -0.764, 1]])
    ]
    outside = abs(winding) < 1e-8 and all(n is not None and n % 2 == 0 for n in rays)
    return {"winding": winding, "ray_counts": rays, "outside": outside}


def _depth_review(meshes, check):
    """Repeat the core probes in both directions. Never clear an untested sample."""
    a, b = check["pair"]
    probes = []
    for source, target in ((a, b), (b, a)):
        # Use the core's same sampler and broad phase, including face centres.
        way = _against(meshes[source], meshes[target], 1.0)
        bad = np.flatnonzero(way.signed < -TOLERANCE_MM)
        if len(bad) + len(probes) > 64:
            return {"resolved": False, "reason": "too many negative samples"}
        for i in bad:
            probes.append(
                {
                    "source": source,
                    "index": int(i),
                    "depth_mm": float(-way.signed[i]),
                    **_outside(meshes[target], way.points[i]),
                }
            )
    deepest = max((p["depth_mm"] for p in probes), default=0.0)
    agree = abs(deepest - check["depth_mm"]) < 1e-8
    return {
        "resolved": bool(probes) and agree and all(p["outside"] for p in probes),
        "reproduced_peak": agree,
        "probes": probes,
    }


def review_depths(meshes, strict):
    """Keep the original result and resolve isolated, sign-only false positives."""
    checks = []
    failures = list(strict["failures"])
    pairs = list(strict["pairs"])
    for check in strict["checks"]:
        if (
            check["failed"]
            and check["method"] == "contact"
            and not check["crossings"]
            and not check["contained"]
            and check["depth_mm"] > TOLERANCE_MM
        ):
            review = _depth_review(meshes, check)
            check = {**check, "depth_review": review}
            if review["resolved"]:
                a, b = check["pair"]
                failures.remove(f"{a} conflicts with {b}")
                pairs.remove([a, b])
                # No claim about a corrected geometric clearance.
                check.update(failed=False, depth_mm=None, sampled_gap_mm=None)
        checks.append(check)
    return {
        **strict,
        "strict": strict,
        "checks": checks,
        "pairs": pairs,
        "failures": failures,
        "passed": not failures,
    }


def make(out: Path):
    """Check each mutually exclusive inventory. Never excuse prior conflicts."""
    from canonical import put, states

    names = ("assembly.npz", "alternate.npz", "envelope.npz", "guide.json")
    inputs = {name: verify_sidecar(out / name) for name in names}
    guide, views = states(out)
    reports = []
    for i, meshes in enumerate(views):
        meta = guide["parts"] if i == 0 else guide["parts"] | guide["alternate"]
        strict = audit(meshes, {k for k in meshes if meta[k]["open"]})
        report = review_depths(meshes, strict)
        if i == 0:
            context = set(guide.get("context", ()))
            report["pipeline_conflicts"] = [
                pair for pair in report["pairs"] if not context.intersection(pair)
            ]
            report["context_conflicts"] = [
                pair for pair in report["pairs"] if context.intersection(pair)
            ]
        reports.append(report)
        print(
            "State", i, len(report["checks"]), "pairs checked,", len(report["failures"]), "failures"
        )
    if any(verify_sidecar(out / name) != sha for name, sha in inputs.items()):
        raise ValueError("Scene changed during contact audit")
    passed = all(r["passed"] for r in reports)
    put(out / "contacts.json", {"passed": passed, "inputs": inputs, "states": reports})
    return passed


if __name__ == "__main__":
    if sys.argv[1:2] == ["make"]:
        from canonical import folder

        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("tag", type=folder)
        parser.add_argument("--seed", action="append", type=Path, default=[])
        args = parser.parse_args(sys.argv[2:])
        for previous in args.seed:
            seed(previous)
        raise SystemExit(0 if make(args.tag) else 2)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--open", action="append", default=[])
    parser.add_argument("--save", type=Path)
    args = parser.parse_args()
    if args.path.is_dir():
        items = {k: v.display for k, v in load_mesh_set(args.path).meshes.items()}
    else:
        verify_sidecar(args.path)
        with np.load(args.path, allow_pickle=False) as data:
            items = {
                s[:-3]: TriangleMesh(data[s], data[s[:-3] + "__f"])
                for s in data.files
                if s.endswith("__v")
            }
    report = audit(items, set(args.open))
    encoded = json.dumps(report, allow_nan=False, indent=2)
    if args.save:
        with args.save.open("x") as out:
            out.write(encoded + "\n")
        write_sidecar(args.save)
    else:
        print(encoded)
    raise SystemExit(0 if report["passed"] else 2)
