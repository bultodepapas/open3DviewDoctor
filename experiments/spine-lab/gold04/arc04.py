"""Small, reversible inferior-rim proposals and fixed native profile checks."""

import sys
from pathlib import Path

import numpy as np
from refine04 import (
    DISCS,
    Plane,
    TriangleMesh,
    barriers,
    compare,
    contours,
    document,
    frame,
    inventory,
    load_views,
    local_views,
    protect,
    put,
    save,
    sealed,
    seed,
    surfaces,
)
from scipy.ndimage import map_coordinates

# isort: split
from canonical import copy_checked

STACKS = ("source", "t1", "stir", "ax5", "fit5")


def anchor(mark, cards):
    s, n, x, y = mark
    card = next(c for c in cards if c["series"] == s and c["slice"] == n and c["accepted"])
    if not (0 <= x < card["size"][0] and 0 <= y < card["size"][1]):
        raise ValueError("Outside frame")
    return (np.asarray(card["matrix"]) @ [x, y, 0, 1])[:3]


def proposals(parts, p):
    m = parts[DISCS[-1]]
    _, normal, z = frame(m)
    d = np.linalg.norm(m.points - p, axis=1)
    if d.min() > 1.0 or normal[d.argmin()] @ z > -0.5:
        raise ValueError("Expected a reviewed inferior surface point")
    gap = np.min(list(barriers(parts, DISCS[-1]).values()), axis=0)
    # Preserve all near interfaces exactly. No blanket dilation, extrapolated
    # disc centre or threshold for the full dark band.
    r = np.maximum(0.0, 1.0 - (d / 5.4) ** 2) ** 3
    w = r * np.clip((gap - 0.6) / 2, 0, 1) ** 2
    out = [m]
    for amp in (0.45, 0.9, 1.35, 1.8):
        test = TriangleMesh(m.points - (amp * w)[:, None] * z, m.triangles)
        candidate, _ = protect(test, m)
        out.append(candidate)
    return out


def profile(lines, x):
    a = np.vstack([l[:-1] for l in lines])
    b = np.vstack([l[1:] for l in lines])
    t = (x[:, None] - a[:, 0]) / np.where(a[:, 0] == b[:, 0], 1e-12, b[:, 0] - a[:, 0])
    return np.where((t >= 0) & (t <= 1), a[:, 1] + t * (b[:, 1] - a[:, 1]), -1).max(1)


def check(candidates, p, views, radius=4.0):
    scores = {}
    for key, (im, t) in zip(views, local_views(views), strict=True):
        q = np.linalg.inv(im.affine) @ np.r_[p, 1.0]
        scale = max(float(np.percentile(im.data[::3, ::3], 99)), 1.0)
        x = q[0] + np.arange(-3, 3.1, 0.25) / im.spacing[0]
        scores[key] = []
        for j in range(max(0, round(q[2]) - 1), min(round(q[2]) + 2, im.shape[2])):
            M = im.affine.copy()
            M[:3, 3] += j * M[:3, 2]
            pl = Plane(im.data[:, :, j], M, t)
            curves = [contours(m, pl) for m in candidates]
            if not all(curves):
                continue
            y = np.stack([profile(lines, x) for lines in curves])
            s = np.arange(-radius, radius + 0.05, 0.1)

            def read(off, y=y, s=s, pl=pl, x=x, scale=scale):
                rows = y[0, :, None] + (s + off) / pl.pitch[1]
                return (
                    map_coordinates(
                        pl.image,
                        [np.broadcast_to(x[:, None], rows.shape), rows],
                        order=1,
                        output=float,
                    )
                    / scale
                )

            slope = (read(0.55) + read(0.95) - read(-0.55) - read(-0.95)) * 0.5
            edge = s[slope.argmax(1)]
            good = (
                (y.min(0) > 0)
                & (np.abs((y[0] - q[1]) * pl.pitch[1]) < 4)
                & (slope.max(1) > 0.11)
                & (abs(edge) < radius - 0.15)
            )
            if good.sum() < 5:
                continue
            dist = np.abs((y[:, good] - y[0, good]) * pl.pitch[1] - edge[good])
            scores[key].append(
                {
                    "slice": j + 1,
                    "central": j == round(q[2]),
                    "rays": int(good.sum()),
                    "mae": dist.mean(1).tolist(),
                    "median_offset": float(np.median(edge[good])),
                }
            )
    return scores


def pick(scores):
    # Require both sagittal contrasts and axial corroboration. Penalise larger
    # edits. Reject a new shape that degrades an adjacent checked plane.
    rows = [(k, r) for k, items in scores.items() for r in items]
    centre = {k: np.asarray(r["mae"]) for k, r in rows if r["central"]}
    if not {"source", "t1"} <= centre.keys() or not {"ax5", "fit5"} & centre.keys():
        return 0
    values = np.array([r["mae"] for k, r in rows if k != "stir" or not r["central"]])
    mid = np.stack(list(centre.values()))
    good = (
        np.all(values <= values[:, :1] + 0.035, 0)
        & (centre["source"] < centre["source"][0])
        & (centre["t1"] < centre["t1"][0])
    )
    axial = np.mean([v for k, v in centre.items() if k in ("ax5", "fit5")], 0)
    good &= axial < axial[0]
    # The central STIR profile can have conflicting peaks. In disagreement,
    # require a majority benefit including STIR and cap the change at half range.
    if "stir" in centre:
        good &= (centre["stir"] <= centre["stir"][0] + 0.035) | (np.arange(len(good)) <= 2)
    good &= mid.mean(0) < mid[:, 0].mean()
    good[0] = True
    return int(np.argmin(np.where(good, mid.mean(0) + 0.022 * np.arange(mid.shape[1]), np.inf)))


def run(old, before, out, volumes, feedback):
    request = document(feedback)
    revision = document(before / "revision.json")
    if (
        request["scene"] != sealed(before / "gold04.blend")
        or revision["gold"] != sealed(before / "gold.npz")
        or revision["parent"] != sealed(old / "release.json")
        or revision["inventory"] != sealed(before / "inventory.json")
        or not document(before / "inventory.json")["passed"]
    ):
        raise ValueError("Unbound review")
    parts = surfaces(before / "gold.npz")
    p = anchor(request["inferior"], document(old / "guide.json")["cards"])
    views = load_views(old, volumes, STACKS)
    trials = proposals(parts, p)
    scores = check(trials, p, views)
    narrow = check(trials, p, views, 2.5)
    selected = pick(scores)
    # Do not substitute a distant peak if comparable short profiles contradict it.
    if any(r["mae"][selected] > r["mae"][0] + 0.035 for rows in narrow.values() for r in rows):
        selected = 0
    print("selected", selected, flush=True)
    for k, rows in scores.items():
        print(
            k,
            [
                (
                    r["slice"],
                    r["central"],
                    round(r["median_offset"], 2),
                    np.round(r["mae"], 3).tolist(),
                )
                for r in rows
            ],
            flush=True,
        )
    if not out:
        return
    hashes = save(out / "trials.npz", {"trial" + str(i): m for i, m in enumerate(trials)})
    parts[DISCS[-1]] = trials[selected]
    stats = compare(
        [surfaces(old / "gold.npz")[DISCS[-1]], trials[0], trials[selected]],
        {k: views[k] for k in STACKS[:3]},
    )
    seed(before / "inventory.json")
    summary = inventory(old, parts)
    put(out / "inventory.json", summary)
    if not summary["passed"]:
        raise ValueError(summary["failures"])
    for f in ("signals.npz", "support.json", "rims.npz", "unassigned.npz"):
        copy_checked(before / f, out / f)
    put(
        out / "revision.json",
        {
            "parent": revision["parent"],
            "prior": sealed(before / "revision.json"),
            "inventory": sealed(out / "inventory.json"),
            "gold": save(out / "gold.npz", parts),
            "quarantined": revision["quarantined"],
            "edge": stats,
            "review": sealed(feedback),
            "trials": hashes,
            "selected": selected,
            "arc": scores,
            "narrow": narrow,
        },
    )


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
