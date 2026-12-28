"""Posterior transition review, with locked interfaces and separate unassigned pieces."""

import sys
from pathlib import Path

import numpy as np
from scipy.ndimage import map_coordinates
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

LAB = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(LAB / x) for x in ("neural03", "gold03", "gold")]
from field import DISCS, document, load_views, put, sealed, surfaces
from outlines import SHIFTS, evidence

# isort: split
from contacts14 import seed
from disc13 import ramp, smooth
from propose import barriers, bounded, frame, local_views
from recheck import protect
from reference import inventory, save

from trasluz.mesh import TriangleMesh, mesh_stats
from trasluz.simulate.section import Plane, contours


def split(m):
    edges = m.triangles[:, [0, 1, 2]].ravel(), m.triangles[:, [1, 2, 0]].ravel()
    n = len(m.points)
    count, lab = connected_components(
        coo_matrix((np.ones(len(edges[0])), edges), shape=(n, n)), directed=False
    )
    out = []
    for k in np.argsort(-np.bincount(lab)):
        tri = m.triangles[lab[m.triangles[:, 0]] == k]
        if len(tri):
            ids, rev = np.unique(tri.ravel(), return_inverse=True)
            out.append(TriangleMesh(m.points[ids], rev.reshape(-1, 3)))
    return out if count > 1 else [m]


def propose(parts, key, views):
    m = parts[key]
    g, n, _z = frame(m)
    p = m.points
    c = p.mean(0)
    # Gate a posterior sector by normal and position. Do not move an interface.
    gate = ramp(n[:, 1], 0.17, 0.76) * ramp(p[:, 1], c[1] + 3, c[1] + 10)
    gap = np.min(list(barriers(parts, key).values()), axis=0)
    limit = 0.115 + np.minimum(2.65, np.maximum(gap - 0.12, 0) * 0.82) * gate
    raw = 0
    total = 0
    for im, t in local_views({"source": views["source"]}):
        sc, w = evidence(im, t, p, n)
        raw += w[:, None] * sc
        total += w
    val = smooth(g, raw, 6) / (0.025 + smooth(g, total, 6)[:, None])
    gain = val - val[:, :1] - 0.025 * SHIFTS - 0.012 * SHIFTS**2
    move = smooth(g, SHIFTS[gain.argmax(1)] * ramp(gain.max(1), 0.02, 0.24), 5)
    motion = n * (move * gate)[:, None]
    result = [m]
    for scale in [0.65, 1.35, 2.3]:
        trial, _h = protect(bounded(m, scale * motion, limit), m)
        assert mesh_stats(trial).watertight and np.array_equal(
            trial.points[limit == 0.115], p[limit == 0.115]
        )
        result.append(trial)
    return result


def compare(candidates, views):
    # Freeze posterior rays on the prior. Relative error against a local positive
    # edge maximum, excluding rays with inadequate increase in the search band.
    by = {}
    for k, (im, t) in zip(views, local_views(views), strict=True):
        scale = max(float(np.percentile(im.data[::3, ::3], 99)), 1e-6)
        rows = []
        for i in range(im.shape[2]):
            M = im.affine.copy()
            M[:3, 3] += i * M[:3, 2]
            pl = Plane(im.data[:, :, i], M, t)
            loops = [contours(m, pl) for m in candidates]
            if not all(loops):
                continue
            pts = np.vstack(loops[0])
            y = pts[pts[:, 0].argmax(), 1]
            grid = np.arange(round(y) - 12, round(y) + 14)

            def profile(lines, grid=grid):
                a = np.vstack([l[:-1] for l in lines])
                b = np.vstack([l[1:] for l in lines])
                alpha = (grid[:, None] - a[:, 1]) / np.where(
                    a[:, 1] == b[:, 1], 1e-12, b[:, 1] - a[:, 1]
                )
                return np.where(
                    (alpha >= 0) & (alpha <= 1), a[:, 0] + alpha * (b[:, 0] - a[:, 0]), -1
                ).max(1)

            x = np.stack(list(map(profile, loops)))
            pos = x[0]
            s = np.arange(-3, 3.1, 0.12)

            def read(h, pos=pos, s=s, pl=pl, grid=grid, scale=scale):
                xx = pos[:, None] + (s + h) / pl.pitch[0]
                return (
                    map_coordinates(
                        pl.image,
                        [xx, np.broadcast_to(grid[:, None], xx.shape)],
                        order=1,
                        output=float,
                    )
                    / scale
                )

            strength = (read(0.48) + read(0.85) - read(-0.48) - read(-0.85)) * 0.5
            edge = s[strength.argmax(1)]
            ok = (
                (x.min(0) > 0)
                & (pos > pts[:, 0].max() - 12)
                & (strength.max(1) > 0.12)
                & (abs(edge) < 2.89)
            )
            if ok.any():
                err = abs((x[:, ok] - pos[ok]) * pl.pitch[0] - edge[ok])
                rows.append({"slice": i + 1, "rays": int(ok.sum()), "mae": err.mean(1).tolist()})
        by[k] = rows
    return by


def choose(scores):
    # Average within series, then across series. Keep the original when the
    # fitting view or the mean of the two check contrasts gets worse.
    if any(not scores[k] for k in ("source", "stir", "t1")):
        return 0
    vals = np.array([np.mean([r["mae"] for r in scores[k]], 0) for k in ("source", "stir", "t1")])
    gain = vals[:, :1] - vals
    good = (gain[0] >= 0) & (gain[1:].mean(0) >= 0)
    return int(np.where(good, gain.mean(0), -np.inf).argmax())


def main(old, out, volumes):
    released = document(old / "release.json")["files"]
    for name in ("gold.npz", "registration.json", "guide.json", "cards.json"):
        if sealed(old / name) != released[name]:
            raise ValueError("Changed parent")
    parts = surfaces(old / "gold.npz")
    key = DISCS[-1]
    views = load_views(old, volumes, ("source", "t1", "stir"))
    choices = propose(parts, key, views)
    scores = compare(choices, views)
    selection = choose(scores)
    print("choice", selection, flush=True)
    for k, v in scores.items():
        print(k, [(r["slice"], np.round(r["mae"], 3).tolist()) for r in v], flush=True)
    parts[key] = choices[selection]
    islands = {}
    for k, m in list(parts.items()):
        if not k.startswith("iliopsoas"):
            continue
        kept, *removed = split(m)
        if removed:
            print("detach", k, len(removed), flush=True)
            parts[k] = kept
            islands.update({k + "_" + str(i): a for i, a in enumerate(removed)})
    if islands:
        save(out / "unassigned.npz", islands)
    seed(old / "gold-audit.json")
    check = inventory(old, parts)
    put(out / "inventory.json", check)
    if not check["passed"]:
        raise ValueError(check["failures"])
    put(
        out / "revision.json",
        {
            "parent": sealed(old / "release.json"),
            "gold": save(out / "gold.npz", parts),
            "selected": selection,
            "edge": scores,
            "quarantined": list(islands),
            "inventory": sealed(out / "inventory.json"),
            "candidates": save(
                out / "rims.npz", {"rim" + str(i): m for i, m in enumerate(choices)}
            ),
        },
    )


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
