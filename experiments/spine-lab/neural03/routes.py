"""Explore hypothetical lumbar exit paths. These are guides, never labelled segmentations."""

import sys
from pathlib import Path

import numpy as np
from field import DISCS, SERIES, Grid, axes, document, load_views, put, sealed
from scipy import ndimage as ndi
from scipy.interpolate import CubicSpline

X = np.arange(4, 29, 2)
Y = np.arange(6, 33, 0.6)
Z = np.arange(-7, 24, 0.6)
RING = np.stack((np.cos(np.arange(16) * np.pi / 8), np.sin(np.arange(16) * np.pi / 8)), axis=1)
OPTIONS = {"geometry": 0.0, "balanced": 1.0, "signal": 2.8, "ring": 2.2, "paired": 3.2}


def signal_plane(d, pitch):
    # Relative low centre with surrounding brighter signal. Vessels can look similar.
    def smooth(s):
        return ndi.gaussian_filter(d.astype("f"), s / pitch)

    central = smooth(0.74)
    around = smooth(2.1)
    return np.clip((around - central) * 4.0, -1.0, 1.0)


class Review:
    def __init__(self, old, volumes):
        self.views = load_views(old, volumes, SERIES)
        cards = document(old / "guide.json")["cards"]
        self.first = {r["series"]: np.array(r["matrix"]) for r in cards if r["slice"] == 1}
        self.ids = {(r["series"], r["slice"]): i for i, r in enumerate(cards, 1)}
        self.filt = {}
        self.norm = {}
        for k, (v, reg) in self.views.items():
            self.norm[k] = max(1e-6, float(np.percentile(v.image.data[::3, ::3, :], 99)))
            if k == "t1":
                self.filt[k] = np.stack(
                    [
                        signal_plane(d / self.norm[k], np.array(v.image.spacing[:2]))
                        for d in np.moveaxis(v.image.data, 2, 0)
                    ],
                    axis=2,
                )

    def indices(self, k, p):
        a = np.linalg.inv(self.first[k])
        q = p @ a[:3, :3].T + a[:3, 3]
        view = self.views[k][0]
        h = np.rint(q[..., 2])
        ok = (
            (abs(q[..., 2] - h) * view.interval_mm <= view.thickness / 2)
            & (h >= 0)
            & (h < view.image.shape[2])
        )
        ok &= ((q[..., :2] > 15) & (q[..., :2] < np.array(view.image.shape[:2]) - 16)).all(-1)
        return q, h, ok

    def score(self, p):
        q, h, ok = self.indices("t1", p)
        q[..., 2] = h
        return np.where(
            ok, ndi.map_coordinates(self.filt["t1"], np.moveaxis(q, -1, 0), order=1), 0.0
        )

    def ring(self, k, p):
        q, h, ok = self.indices(k, p)
        vol = self.views[k][0].image
        pts = q[ok].copy()
        pts[:, 2] = h[ok]
        score = np.zeros_like(h)
        offsets = np.c_[RING * 3.25 / vol.spacing[:2], np.zeros(len(RING))]
        offsets = np.vstack([np.zeros(3), offsets])
        probes = (pts[:, None, :] + offsets[None, :, :]).transpose(2, 0, 1)
        data = ndi.map_coordinates(vol.data, probes, order=1, output=float) / self.norm[k]
        contrast = data[:, 1:] - data[:, 0:1]
        # Require a brighter surround in many directions, with a soft tilt penalty.
        gain = np.tanh(np.median(contrast, axis=1) * 3.75) * np.mean(contrast > 0.03, axis=1)
        score[ok] = gain * np.exp(-2 * (q[..., 2][ok] - h[ok]) ** 2)
        return score

    def audit(self, k, p):
        # Sample the actual intersections with acquired planes, never interpolate between slices.
        q, _, _ = self.indices(k, p)
        v = self.views[k][0]
        rows = []
        for n in range(v.image.shape[2]):
            ids = np.flatnonzero((q[:-1, 2] <= n) != (q[1:, 2] <= n))
            for i in ids:
                a, b = q[i], q[i + 1]
                t = (n - a[2]) / (b[2] - a[2])
                uv = (a + (b - a) * t)[:2]
                world = p[i] * (1 - t) + p[i + 1] * t
                pts = np.vstack(
                    [
                        uv,
                        uv + RING * 2.8 / v.image.spacing[:2],
                        uv + RING * 3.7 / v.image.spacing[:2],
                    ]
                )
                values = (
                    ndi.map_coordinates(
                        v.image.data[:, :, n], pts.T, order=1, output=float, cval=np.nan
                    )
                    / self.norm[k]
                )
                if not np.isfinite(values).all():
                    continue
                ring = np.mean(values[1:].reshape(2, -1), axis=0)
                diff = ring - values[0]
                normal = np.linalg.norm((b[:2] - a[:2]) * v.image.spacing[:2])
                slant = normal / (abs(b[2] - a[2]) * v.interval_mm)
                rows.append(
                    {
                        "series": k,
                        "card": self.ids[k, n + 1],
                        "slice": n + 1,
                        "uv": uv.tolist(),
                        "xyz": world.tolist(),
                        "contrast": float(np.median(diff)),
                        "brighter": int((diff > 0.035).sum()),
                        "oblique": bool(slant > 2),
                        "index": int(i),
                    }
                )
        return rows


def track(cost, dy, dz):
    """Viterbi path on a band of local sagittal sections, with a soft descending prior."""
    dist = cost[0].copy()
    history = []
    for n in range(1, len(cost)):
        best = np.full_like(dist, np.inf)
        back = np.zeros((*dist.shape, 2), dtype=int)
        for y in range(-6, 5):
            for z in range(-7, 3):
                penalty = 0.38 * ((0.6 * y - dy[n - 1]) ** 2 + (0.6 * z - dz[n - 1]) ** 2)
                q = np.roll(dist, (y, z), axis=(0, 1)) + penalty
                if y > 0:
                    q[:y] = np.inf
                if y < 0:
                    q[y:] = np.inf
                if z > 0:
                    q[:, :z] = np.inf
                if z < 0:
                    q[:, z:] = np.inf
                m = q < best
                back[m] = [y, z]
                best[m] = q[m]
        dist = cost[n] + best
        history.append(back)
    if not np.isfinite(dist).any():
        return None
    last = np.array(np.unravel_index(dist.argmin(), dist.shape))
    indices = [last]
    for prev in reversed(history):
        last = last - prev[tuple(last)]
        indices.append(last)
    return np.array(indices[::-1])


def guide(grid, k, sgn, review):
    origin, frame = axes(grid.meshes[k])
    span = np.percentile((grid.meshes[k].points - origin) @ frame[1], 98)
    # The first part starts inside the canal and bends out under the pedicle.
    vs = grid.centre(origin[2] + np.arange(-6, 32))
    local = (vs - origin) @ frame.T
    ay = np.interp(17, local[:, 2], local[:, 1])
    ax = np.interp(17, local[:, 2], local[:, 0])
    x = X * sgn + ax
    y = np.interp(X, [4, 10, 16, 21, 28], [ay - 0.7, ay - 1.6, span + 4.8, span + 2, span - 4])
    z = np.interp(X, [4, 10, 16, 21, 28], [18, 12.2, 9.1, 6.0, 0.0])
    local = np.stack(np.meshgrid(x, Y, Z, indexing="ij"), -1)
    p = local @ frame + origin
    clear = grid.sample("dist", p)
    canal = grid.sample("inside", p)
    signal = review.score(p)
    ring = review.ring("t1", p)
    both = review.ring("source", p)
    near = X[:, None, None] == 4
    aperture = (X[:, None, None] >= 10) & (X[:, None, None] <= 20)
    roof = np.zeros_like(clear)
    for h in np.arange(2, 16, 1.25):
        roof = np.maximum(roof, grid.sample("labels", p + h * frame[2]) == 1 + list(DISCS).index(k))
    shape = ((local[..., 1] - y[:, None, None]) / 3.5) ** 2 + (
        (local[..., 2] - z[:, None, None]) / 3.25
    ) ** 2
    cost = shape + 0.36 * np.maximum(3.7 - clear, 0) ** 2 + aperture * (1 - roof) * 0.65
    cost += near * (np.maximum(3 - canal, 0) ** 2 + shape * 2)
    cost[(clear < 1.65) | (near & (canal < 1.5))] = np.inf
    trials = {}
    for name, w in OPTIONS.items():
        evidence = signal
        if name == "ring":
            evidence = ring * 1.8 + 0.55 * signal
        if name == "paired":
            evidence = np.minimum(ring, both) + 0.6 * (ring + both) + 0.4 * signal
        ids = track(
            cost - w * evidence * ((X >= 10) & (X <= 24))[:, None, None], np.diff(y), np.diff(z)
        )
        if ids is None:
            continue
        raw = p[np.arange(len(X)), ids[:, 0], ids[:, 1]]
        smooth = ndi.gaussian_filter1d(raw, 0.8, axis=0, mode="nearest")
        points = CubicSpline(X, smooth)(np.linspace(X[0], X[-1], 97))
        row = (points - origin) @ frame.T
        rad = abs(row[:, 0] - ax)
        hits = []
        for stack in SERIES:
            for h in review.audit(stack, points):
                h["lateral"] = float(rad[h["index"]])
                if 9 <= h["lateral"] <= 24:
                    hits.append(h)
        trials[name] = {
            "exit": points.tolist(),
            "hits": hits,
            "aperture": int(roof[np.arange(len(X)), ids[:, 0], ids[:, 1]][3:9].sum()),
            "clear": float(grid.sample("dist", points).min()),
            "entry": float(grid.sample("inside", points[:1])[0]),
        }
    return trials


def run(old, out, volumes):
    if document(out / "basis.json")["files"]["release.json"] != sealed(old / "release.json"):
        raise ValueError("Different parent")
    review = Review(old, volumes)
    grid = Grid(out)
    records = {}
    for i, k in enumerate(DISCS[1:], 1):
        for bank, s in enumerate((1, -1)):
            key = f"L{i}_{'AB'[bank]}"
            trials = guide(grid, k, s, review)
            records[key] = trials
            for name, r in trials.items():
                print(
                    key,
                    name,
                    round(r["clear"], 2),
                    r["aperture"],
                    " ".join(
                        j
                        + ":"
                        + str(
                            [
                                round(h["contrast"], 2)
                                for h in r["hits"]
                                if h["series"] == j and not h["oblique"]
                            ]
                        )
                        for j in ("t1", "source", "ax" + str(i))
                    ),
                    flush=True,
                )
    put(out / "trials.json", {"basis": sealed(out / "basis.json"), "trials": records})


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
