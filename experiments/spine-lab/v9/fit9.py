"""V9. Limit Blender and image-guided proposals in the registered patient frame."""

import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
LAB = HERE.parent
sys.path[:0] = [str(LAB / v) for v in ("v8", "v7", "v6", "v4", ".")]
from fairing import FEATURE, edge_weights, normal_roughness, propose, rowdot
from native8 import checked
from refine import fit_views
from stage6 import verified, write
from support_map import aggregate, observe, surface_data
from surface import adjacency, group, read
from trial import save

from trasluz.core.hashing import sha256_file, verify_sidecar, write_sidecar
from trasluz.mesh.distance import distance_to_surface
from trasluz.mesh.surface import TriangleMesh, mesh_stats, signed_volume_mm3

NATIVE = ("smooth", "paired", "laplace")
METHODS = (*NATIVE, "hc", "bilateral", "signal", "hybrid")
LIMIT = 0.16
STOP, FREE = 0.60, 1.85
MAX_VOLUME = 0.008
MIN_AREA = 0.35
TARGETS = ("vertebrae", "discs")


def parent(data):
    seven, eight = data / "round7", data / "round8"
    current = verified(eight / "manifest.json")
    if current["version"] != 8 or current["parent"] != verify_sidecar(seven / "manifest.json"):
        raise ValueError("Expected an intact V8 archive")
    prev = verified(seven / "manifest.json")["files"]
    scene = verified(checked(eight, "reopened.json", current["files"]))
    if scene["inputs"]["combined.npz"] != prev["combined.npz"]:
        raise ValueError("V8 surface mismatch")
    for name in ("combined.npz", "v7.npz", "support.npz", "support.json", "planes.json"):
        checked(seven, name, prev)
    meta = verified(seven / "support.json")
    if meta["model_sha256"] != prev["v7.npz"] or meta["support_sha256"] != prev["support.npz"]:
        raise ValueError("Stale support map")
    for folder, label in [("base", "base"), ("axial-fit", "axial_fit")]:
        if sha256_file(data / folder / "registration.json") != meta["registration_sha256"][label]:
            raise ValueError("Changed registration")
    return seven


def taper(distance):
    t = np.clip((distance - STOP) / (FREE - STOP), 0, 1)
    return t * t * (3 - 2 * t)


def clearance(key, parts):
    """Exact triangle distance up to FREE. Ignore objects outside the expanded bounding box."""
    x = parts[key].points
    lo, hi = x.min(0) - FREE, x.max(0) + FREE
    distances = np.full(len(x), FREE)
    for name, m in parts.items():
        if key == name:
            continue
        a, b = m.points.min(0), m.points.max(0)
        if (a > hi).any() or (b < lo).any():
            continue
        keep = ((x >= a - FREE) & (x <= b + FREE)).all(axis=1)
        if keep.any():
            distances[keep] = np.minimum(distances[keep], distance_to_surface(x[keep], m))
    return distances


def observations(fields, codes):
    """Only same-sign corroboration earns full fit weight. Opposite signs veto movement."""
    valid = np.isfinite(fields)
    low = np.where(valid, fields, np.inf).min(0)
    high = np.where(valid, fields, -np.inf).max(0)
    reject = (codes == 3) | ((low < 0) & (high > 0))
    ok = valid.any(0) & ~reject
    target = np.zeros(len(codes))
    target[ok] = 0.5 * (low[ok] + high[ok])
    weight = np.where(ok, np.where(codes == 2, 1.0, 0.38), 0.0)
    return target, weight, reject


def prepare(data, out):
    previous = parent(data)
    parts = read(previous / "combined.npz")
    core = {k: m for k, m in parts.items() if group(k) in TARGETS}
    x = np.concatenate([m.points for m in core.values()])
    n = np.concatenate([surface_data(m)[0] for m in core.values()])
    rows = []
    for name, image, reg in fit_views(data / "base", data / "axial-fit"):
        d, axis, record = observe(image, reg, x, n)
        rows.append((name, d, axis))
        print(name, record["retained"], flush=True)
    codes, shifts = aggregate(rows)
    controls = np.load(previous / "support.npz", allow_pickle=False)
    target, weight, blocked = observations(np.stack([r[1] for r in rows]), codes)
    arrays = {}
    offset = 0
    stats = {}
    for k, m in core.items():
        sel = slice(offset, offset + len(m.points))
        if not np.array_equal(controls[k], codes[sel]) or not np.allclose(
            controls[k + "__shift"], shifts[sel]
        ):
            raise ValueError("Failed to reproduce V8 evidence")
        gap = clearance(k, parts)
        arrays[k] = np.stack([target[sel], weight[sel], blocked[sel], gap])
        stats[k] = {
            "anchored": int((weight[sel] > 0).sum()),
            "blocked": int(blocked[sel].sum()),
            "protected": int((gap <= STOP).sum()),
            "vertices": len(m.points),
        }
        offset = sel.stop
    path = out / "anchors.npz"
    with path.open("xb") as f:
        np.savez_compressed(f, **arrays)
    write(
        out / "anchors.json",
        {
            "parent": verify_sidecar(data / "round8/manifest.json"),
            "core": verify_sidecar(previous / "v7.npz"),
            "parts": stats,
            "views": [r[0] for r in rows],
            "fields": write_sidecar(path),
        },
    )
    print("Evidence verified", len(core), flush=True)


def hc(mesh):
    """Two HC-style updates with the original positions as the fixed reference."""
    g = adjacency(mesh)
    ref = mesh.points
    x = ref
    for _ in range(2):
        smooth = g @ x
        residual = smooth - 0.5 * (ref + x)
        x = smooth - 0.6 * residual - 0.4 * (g @ residual)
    return x - ref


def guidance(mesh, fields):
    """Screened graph relaxation. Neighbors may vote only across local, similar tangents."""
    target, weight, stop, gap = fields
    normals = mesh.point_normals()
    adj = edge_weights(mesh, adjacency(mesh), normals, 0.48, 25)
    context = taper(gap) * (stop == 0)
    evidence = weight * context
    # Two hops give smooth transition to pinned regions. Do not diffuse across vetoes.
    first = (adj @ evidence) * context
    influence = np.maximum.reduce(
        [weight, np.minimum(1.0, 2 * first), np.minimum(1.0, 2 * (adj @ first))]
    )
    mask = context * np.minimum(1.0, 1.75 * influence)
    value = np.clip(target, -0.32, 0.32)
    q = np.zeros_like(value)
    denom = weight + 0.18 + 0.8 * np.asarray(adj.sum(axis=1)).ravel()
    for _ in range(8):
        q = context * (weight * value + 0.8 * (adj @ q)) / denom
    return normals, mask, q


def constrain(mesh, shift, mask, normals):
    """Backtrack the whole component to retain correspondence, oriented area and volume."""
    if (
        not np.isfinite(shift).all()
        or not np.isfinite(mask).all()
        or not ((mask >= 0) & (mask <= 1)).all()
    ):
        raise ValueError("Invalid proposal")
    base = signed_volume_mm3(mesh)
    if base <= 0 or not mesh_stats(mesh).watertight:
        raise ValueError("Invalid reference")
    areas = mesh.area_vectors()
    power = rowdot(areas, areas)
    if np.any(power <= 1.0e-20):
        raise ValueError("Degenerate face")
    delta = mask * np.clip(shift, -LIMIT, LIMIT)
    for step in range(10):
        changed = TriangleMesh(mesh.points + normals * (delta * 0.5**step)[:, None], mesh.triangles)
        ratio = rowdot(areas, changed.area_vectors()) / power
        volume = signed_volume_mm3(changed) / base - 1
        if ratio.min() >= MIN_AREA and abs(volume) <= MAX_VOLUME:
            dist = np.linalg.norm(changed.points - mesh.points, axis=1)
            if dist.max() > LIMIT + 1e-9 or (dist[mask == 0] != 0).any():
                raise ValueError("Guard failure")
            return changed, {
                "halvings": step,
                "moved": int((dist > 1e-5).sum()),
                "max_mm": float(dist.max()),
                "mean_mm": float(dist.mean()),
                "p95_mm": float(np.percentile(dist, 95)),
                "volume_pct": float(100 * volume),
                "min_projected": float(ratio.min()),
                "area_pct": float(
                    100
                    * (
                        np.linalg.norm(changed.area_vectors(), axis=1).sum() / np.sqrt(power).sum()
                        - 1
                    )
                ),
                "roughness_pct": float(
                    100 * (normal_roughness(changed) / max(normal_roughness(mesh), 1.0e-12) - 1)
                ),
            }
    raise ValueError("No acceptable step")


def develop(data, out):
    prev = parent(data)
    meta = verified(out / "anchors.json")
    raw = verified(out / "modifiers.json")
    if (
        raw["input_sha256"] != meta["core"]
        or meta["core"] != verify_sidecar(prev / "v7.npz")
        or raw["output_sha256"] != verify_sidecar(out / "modifiers.npz")
        or meta["fields"] != verify_sidecar(out / "anchors.npz")
        or meta["parent"] != verify_sidecar(data / "round8/manifest.json")
    ):
        raise ValueError("Input mismatch")
    proposals = np.load(out / "modifiers.npz", allow_pickle=False)
    fields = np.load(out / "anchors.npz", allow_pickle=False)
    core = read(prev / "v7.npz")
    cases = {tag: dict(core) for tag in METHODS}
    stats = {tag: {} for tag in METHODS}
    for k, m in core.items():
        if group(k) not in TARGETS:
            continue
        normals, mask, fit = guidance(m, fields[k])
        raw = {tag: rowdot(proposals[k + "__" + tag] - m.points, normals) for tag in NATIVE}
        raw["hc"] = rowdot(hc(m), normals)
        raw["bilateral"] = rowdot(propose(m, **FEATURE), normals)
        raw["signal"] = fit
        raw["hybrid"] = 0.82 * fit + 0.45 * raw["paired"] + 0.28 * raw["bilateral"]
        for tag in METHODS:
            cases[tag][k], stats[tag][k] = constrain(m, raw[tag], mask, normals)
    hashes = {tag: save(out / (tag + ".npz"), parts) for tag, parts in cases.items()}
    write(
        out / "recipes.json",
        {
            "models": hashes,
            "baseline": meta["core"],
            "stats": stats,
            "evidence": verify_sidecar(out / "anchors.json"),
            "blender": verify_sidecar(out / "modifiers.json"),
        },
    )
    print("Methods", list(hashes))


if __name__ == "__main__":
    {"prepare": prepare, "develop": develop}[sys.argv[1]](Path(sys.argv[2]), Path(sys.argv[3]))
