"""Separate illustrative trajectories from repeatable contrast at actual sagittal crossings."""

import sys
from pathlib import Path

import numpy as np
from field import BONES, DISCS, Grid, document, put, sealed
from scipy import ndimage as ndi
from scipy.spatial import cKDTree

# isort: split
from reference import save

from trasluz.mesh.contact import self_crossings
from trasluz.mesh.distance import signed_distance_to_surface
from trasluz.mesh.surface import TriangleMesh, mesh_stats


def paired(trial):
    sides = [
        [h for h in trial["hits"] if h["series"] == s and not h["oblique"]]
        for s in ("t1", "source")
    ]
    pairs = []
    for a in sides[0]:
        if not sides[1]:
            break
        b = min(sides[1], key=lambda h: np.linalg.norm(np.subtract(a["xyz"], h["xyz"])))
        if np.linalg.norm(np.subtract(a["xyz"], b["xyz"])) > 1.85:
            continue
        if min(x["contrast"] for x in (a, b)) > 0.055 and min(x["brighter"] for x in (a, b)) >= 10:
            pairs.append([a["card"], b["card"]])
    return pairs


def select(options):
    scores = {}
    for name, r in options.items():
        if r["clear"] < 1.85 or r["entry"] < 1.1 or r["aperture"] < 2:
            continue
        hits = paired(r)
        # Geometry fallback if there is no paired support. Axial contrast stays outside selection.
        if name != "geometry" and not hits:
            continue
        val = sum(
            min(h["contrast"], 0.26)
            for h in r["hits"]
            if h["series"] in ("t1", "source") and not h["oblique"]
        )
        scores[name] = len(hits) + 0.28 * val + 0.035 * r["aperture"] - 0.04 * (name != "geometry")
    return max(scores, key=scores.get) if scores else None


def centreline(g, n, s, exit_path):
    # Offsets separate schematic bundles. They are not traces of individuals or an anatomical count.
    low = exit_path[0, 2] if n < 6 else g.meshes["spinal_canal"].points[:, 2].min() + 7
    cord = g.meshes["spinal_cord"]
    end = cord.points[:, 2].min()
    high = min(cord.points[:, 2].max() - 1, end + (7 - n) * 1.85)
    if high < low:
        raise ValueError("No room below cord")
    z = np.linspace(high, low, max(4, int((high - low) / 0.36) + 1))
    p = g.centre(z)
    phase = (z - high) / 26 + n * 0.55
    dx = 0.66 + (6 - n) * 0.87 + 0.15 * np.sin(phase)
    dy = 2.15 + 0.77 * np.clip((z - 98) / 25, 0, 1) - (6 - n) * 0.69 + 0.31 * np.cos(phase)
    p[:, 0] += s * dx
    p[:, 1] += dy
    # A shared slowly rotating fan spreads the strands within the canal.
    theta = 0.24 * np.sin((z - 46) / 16) + 0.11 * np.cos(z / 7)
    p[:, 0] += dy * np.sin(theta)
    p[:, 1] -= s * dx * np.sin(theta)
    if n < 6:
        # Ease the bend in the short proximal part only.
        blend = np.clip(1 - (z - low) / 15, 0, 1)
        p += ((blend**2 * (3 - 2 * blend))[:, None]) * (exit_path[0] - p[-1])
    # Stagger proximal ends near the anterior surface. Stop short of contact.
    use = z > end - 11
    region = cord.points[(cord.points[:, 2] >= end) & (cord.points[:, 2] < high + 1)]
    xc = (region[:, 0].max() + region[:, 0].min()) / 2
    width = np.ptp(region[:, 0]) * 0.5
    target = p[use].copy()
    target[:, 0] = xc + s * width * (6.5 - n) / 5.8
    start = region[:, 1].min() - 3
    y = np.arange(start, region[:, 1].max(), 0.12)
    points = np.repeat(target[:, None, :], len(y), axis=1)
    points[:, :, 1] = y
    points[:, :, 2] = np.maximum(points[:, :, 2], end + 1.7)
    dist = signed_distance_to_surface(points.reshape(-1, 3), cord).reshape(-1, len(y))
    target[:, 1] = y[np.argmin(abs(dist - 0.62) + np.arange(len(y)) * 0.001, axis=1)]
    for j in range(len(y)):
        ids = (dist[:, j] < 0.63) & (y[j] < target[:, 1])
        target[ids, 1] = y[j]
    target[:, 1] = ndi.gaussian_filter1d(target[:, 1], 2.2)
    w = np.clip((z[use] - end + 11) / 11, 0, 1)
    p[use] += (target - p[use]) * (w * w * (3 - 2 * w))[:, None]
    if n < 6:
        p = np.vstack([p[:-1], exit_path])
    arc = np.r_[0, np.linalg.norm(np.diff(p, axis=0), axis=1).cumsum()]
    start = arc[len(z) - 1]
    t = np.linspace(0, arc[-1], int(arc[-1] / 0.24) + 2)
    center = np.stack([np.interp(t, arc, x) for x in p.T], axis=1)
    center = ndi.gaussian_filter1d(center, 2.6, axis=0, mode="nearest")
    # An illustrative taper and broad transition, never a localised ganglion.
    d = t - start
    width = 0.34 + 0.045 * np.cos(phase[0] + 0.04 * t)
    if n < 6:
        width += 0.49 / (1 + np.exp(-d / 4)) + 0.43 * np.exp(-0.5 * ((d - 17) / 4.6) ** 2)
    width *= np.minimum(1, (np.minimum(t, t[-1] - t) + 0.22) / 1.55) ** 0.6
    return center, width, d


def normalise(x):
    length = np.linalg.norm(x, axis=-1, keepdims=True)
    if np.any(length < 1e-9):
        raise ValueError("Degenerate path")
    return x / length


def sweep(p, r, count=16):
    tangent = normalise(np.gradient(p, axis=0))
    start = np.eye(3)[abs(tangent[0]).argmin()]
    cross = []
    for v in tangent:
        start = normalise(start - v * np.dot(start, v))
        cross.append(start)
    cross = np.asarray(cross)
    angles = np.arange(count) * 2 * np.pi / count
    pts = p[:, None, :] + r[:, None, None] * (
        np.cos(angles)[None, :, None] * cross[:, None, :]
        + np.sin(angles)[None, :, None] * np.cross(tangent, cross)[:, None, :]
    )
    a = np.arange(len(p) * count).reshape(len(p), count)
    b = np.roll(a, -1, axis=1)
    tri = np.vstack(
        [
            np.stack(ids, -1).reshape(-1, 3)
            for ids in ((a[:-1], b[:-1], a[1:]), (b[:-1], b[1:], a[1:]))
        ]
    )
    c = np.full(count, pts.size // 3)
    tri = np.vstack([tri, np.stack([c, b[0], a[0]], 1), np.stack([c + 1, a[-1], b[-1]], 1)])
    return TriangleMesh(np.vstack([pts.reshape(-1, 3), p[0], p[-1]]), tri)


def margins(g, curves):
    # A ball centred at either endpoint encloses a swept strip when its radius
    # covers the larger endpoint radius plus the chord. Use midpoint balls instead.
    mid = [(p[1:] + p[:-1]) / 2 for p, r, d in curves.values()]
    half = [np.linalg.norm(np.diff(p, axis=0), axis=1) / 2 for p, r, d in curves.values()]
    q = np.vstack(mid)
    dist = np.full(len(q), np.inf)
    for k in (*BONES, *DISCS, "spinal_cord"):
        m = g.meshes[k]
        ok = np.all((q >= m.points.min(0) - 4) & (q <= m.points.max(0) + 4), axis=1)
        if ok.any():
            dist[ok] = np.minimum(dist[ok], signed_distance_to_surface(q[ok], m))
    bound = np.split(dist, np.cumsum([len(x) for x in mid])[:-1])
    for i, ((k, (p, r, d)), q, h) in enumerate(zip(curves.items(), mid, half, strict=True)):
        others = np.vstack(mid[:i] + mid[i + 1 :])
        idx = cKDTree(others).query(q)[0]
        # Both neighbouring paths fit inside disjoint midpoint balls.
        room = np.minimum(bound[i] - 0.08, idx * 0.485) - h
        allowed = np.minimum(np.r_[room[0], room], np.r_[room, room[-1]])
        r[:] = np.minimum(r, ndi.minimum_filter1d(allowed, 5))
        print(k, "floor", round(float(r.min()), 3), "pinched", int((r < 0.16).sum()), flush=True)
        if np.any(r <= 0.05):
            raise ValueError("Cannot resolve illustrative paths near " + k)
        if np.any(np.maximum(r[1:], r[:-1]) > room + 1e-8):
            raise ValueError("Unbounded sweep")


def build(out):
    g = Grid(out)
    trials = document(out / "trials.json")
    if trials["basis"] != sealed(out / "basis.json"):
        raise ValueError("Stale trials")
    records = {}
    curves = {}
    for n in range(1, 7):
        for bank, s in zip("AB", (1, -1), strict=True):
            k = (f"L{n}" if n < 6 else "tail") + "_" + bank
            info = {"level": n, "bank": bank, "pairs": [], "hits": [], "method": "schematic"}
            path = None
            if n < 6:
                trial = trials["trials"][k]
                name = select(trial)
                if not name:
                    raise ValueError("No admissible corridor for " + k)
                path = np.array(trial[name]["exit"])
                info.update(method=name, pairs=paired(trial[name]), hits=trial[name]["hits"])
                print(k, name, info["pairs"], flush=True)
            curves[k] = centreline(g, n, s, path)
            records[k] = info
    margins(g, curves)
    meshes = {}
    for k, (p, r, d) in curves.items():
        m = sweep(p, r)
        st = mesh_stats(m)
        if (
            not st.watertight
            or st.signed_volume_mm3 <= 0
            or len(self_crossings(m, tolerance_mm=1e-6))
        ):
            raise ValueError("Invalid sweep " + k)
        if (g.sample("inside", p[d < -4]) < 0.5).any():
            raise ValueError("Uncontained proximal path " + k)
        meshes[k] = m
        records[k].update(path=p.tolist(), exit_index=int(np.argmin(abs(d))))
    put(
        out / "guides.json",
        {
            "basis": sealed(out / "basis.json"),
            "trials": sealed(out / "trials.json"),
            "geometry": save(out / "guides.npz", meshes),
            "records": records,
            "scope": "Illustrative paths only. No tissue labels.",
        },
    )


if __name__ == "__main__":
    build(Path(sys.argv[1]))
