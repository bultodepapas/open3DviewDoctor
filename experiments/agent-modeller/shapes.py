"""Build a reference shape of the lumbar vertebra from labelled thin MRI of many people.

python shapes.py <folder with *_t2_SPACE.mha masks> <out.npz> [--without 5,7,...] [--workers 4]

Source: SPIDER (van der Graaf et al., CC BY 4.0), the masks of its T2 SPACE series, 0.9 mm slices.
Only whole vertebrae are used. Each enters twice, once mirrored, so that the reference has no side.

Every vertebra is met by one template that is moved, scaled and bent onto it; the mean of all is the
next template. The spread around the last mean, after place, turn and size are taken out, gives the
modes. Writes the file that studio/modeler/reference.py reads, and a record beside it.
"""

from __future__ import annotations

import argparse
import json
import sys
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from scipy import ndimage
from scipy.spatial import cKDTree

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "studio"), str(ROOT / "experiments" / "thick-slice")]
from common import DEV, HELD_OUT, load_mha
from modeler import meshes
from modeler.reference import _bend, _Rows

LEVELS = (1, 2, 3, 4, 5)  # counted from the lowest one with a disc below it
MODES = 24


def even(mask, affine, step):
    """The structure's surface on an even LPS grid of ``step`` mm, smoothed by about half a step."""
    spacing = np.linalg.norm(affine[:3, :3], axis=0)
    soft = ndimage.gaussian_filter(np.pad(mask, 6).astype(np.float32), 0.45 * step / spacing)
    at = np.argwhere(mask)
    places = at @ affine[:3, :3].T + affine[:3, 3]
    low, high = places.min(axis=0) - 3 * step, places.max(axis=0) + 3 * step
    shape = np.ceil((high - low) / step).astype(int) + 1
    grid = np.stack(np.meshgrid(*map(np.arange, shape), indexing="ij"), axis=-1) * step + low
    back = np.linalg.inv(affine)
    index = grid @ back[:3, :3].T + back[:3, 3] + 6
    value = ndimage.map_coordinates(soft, index.reshape(-1, 3).T, order=1, cval=0.0).reshape(shape)
    name, count = ndimage.label(value > 0.5)
    if count > 1:
        size = np.bincount(name.ravel())
        value[(name > 0) & (name != 1 + size[1:].argmax())] = 0
    points, triangles = meshes.surface_of(value - 0.5)
    points = points * step + low
    return points, meshes.outward(points, triangles)


def whole(volume, label):
    """The mask of one vertebra in a box of its own; None if the scan or the picture cuts it."""
    where = ndimage.find_objects(volume.data, max_label=label)[label - 1]
    if where is None:
        return None
    if any(s.start == 0 or s.stop == n for s, n in zip(where, volume.shape, strict=True)):
        return None
    mask = volume.data[where] == label
    affine = volume.affine.copy()
    affine[:3, 3] = volume.index_to_patient([s.start for s in where])
    return mask, affine


def targets(path):
    volume = load_mha(path)
    volume = volume.with_data(volume.data.astype(np.uint8))
    out = []
    for label in LEVELS:
        found = whole(volume, label)
        if found is None:
            continue
        points, triangles = even(*found, 1.0)
        out.append((f"{path.name.split('_')[0]}-{label}", points, triangles))
        flipped = points * [-1, 1, 1]
        out.append((f"{path.name.split('_')[0]}-{label}m", flipped, triangles[:, ::-1]))
    return out


def similarity(a, b):
    """Turn, scale and shift that take ``a`` onto ``b``, point by point."""
    ca, cb = a.mean(axis=0), b.mean(axis=0)
    u, s, v = np.linalg.svd((a - ca).T @ (b - cb))
    d = np.diag([1, 1, np.sign(np.linalg.det(u @ v))])
    turn = (u @ d @ v).T
    scale = (s * np.diag(d)).sum() / ((a - ca) ** 2).sum()
    return turn, scale, cb - scale * ca @ turn.T


def met(task):
    """The template bent onto one vertebra, back in the template's own frame."""
    (mean, triangles), (name, goal, faces) = task
    normal_goal, _ = meshes.normals(goal, faces)
    tree = cKDTree(goal)
    size = np.ptp(goal, axis=0)[1] / np.ptp(mean, axis=0)[1]
    best = None
    for tilt in np.radians([-40, -20, 0, 20, 40]):
        c, s = np.cos(tilt), np.sin(tilt)
        points = size * mean @ np.array([[1, 0, 0], [0, c, -s], [0, s, c]]).T + goal.mean(axis=0)
        for _ in range(25):
            normal, _ = meshes.normals(points, triangles)
            d, near = tree.query(points)
            ok = (np.einsum("ij,ij->i", normal, normal_goal[near]) > 0.3) & (d < max(12, 2 * np.median(d)))
            turn, scale, shift = similarity(points[ok], goal[near[ok]])
            points = scale * points @ turn.T + shift
        d = np.concatenate([tree.query(points)[0], cKDTree(points).query(goal[::4])[0]]).mean()
        if best is None or d < best[0]:
            best = d, points
    points = best[1]
    for stiff, reach in ((60, 12), (30, 10), (15, 8), (8, 6), (4, 5), (2, 4), (1, 4), (0.5, 3), (0.3, 3)):
        normal, _ = meshes.normals(points, triangles)
        rows = []
        d, near = tree.query(points)
        agree = np.einsum("ij,ij->i", normal, normal_goal[near])
        ok = np.flatnonzero((d < reach) & (agree > 0.2))
        by = np.einsum("ij,ij->i", goal[near[ok]] - points[ok], normal_goal[near[ok]])
        one = np.ones((len(ok), 1))
        rows.append(_Rows(ok[:, None], one, normal_goal[near[ok]], by, 1 / (1 + (by / reach) ** 2)))
        some = np.arange(0, len(goal), 2)
        d, near = cKDTree(points).query(goal[some])
        agree = np.einsum("ij,ij->i", normal[near], normal_goal[some])
        ok = (d < reach) & (agree > 0.2)
        by = np.einsum("ij,ij->i", goal[some[ok]] - points[near[ok]], normal_goal[some[ok]])
        one = np.ones((ok.sum(), 1))
        rows.append(_Rows(near[ok, None], one, normal_goal[some[ok]], by, 1 / (1 + (by / reach) ** 2)))
        points = points + _bend(points, triangles, rows, stiff, 1e-4)
    left = np.concatenate([tree.query(points)[0], cKDTree(points).query(goal)[0]])
    turn, scale, shift = similarity(points, mean)
    return name, scale * points @ turn.T + shift, float(left.mean()), float(np.percentile(left, 95))


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("masks", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--without", default=",".join(map(str, (*DEV, *HELD_OUT))))
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--rounds", type=int, default=3)
    a = p.parse_args()
    left_out = set(a.without.split(","))
    files = [f for f in sorted(a.masks.glob("*.mha")) if f.name.split("_")[0] not in left_out]
    with Pool(a.workers) as pool:
        goals = [g for some in pool.map(targets, files, chunksize=1) for g in some]
        print(len(files), "people,", len(goals) // 2, "vertebrae", flush=True)
        # The template is a coarser surface of the vertebra of middle size among the third ones.
        thirds = sorted((g for g in goals if g[0].endswith("-3")), key=lambda g: np.ptp(g[1], axis=0)[1])
        name, points, _ = thirds[len(thirds) // 2]
        number = name.split("-")[0]
        found = whole(load_mha(next(f for f in files if f.name.split("_")[0] == number)), 3)
        points, triangles = even(*found, 2.1)
        mean = points - points.mean(axis=0)
        for n in range(a.rounds):
            done = pool.map(met, [((mean, triangles), g) for g in goals], chunksize=1)
            good = [d for d in done if d[3] < 2.5]
            x = np.stack([d[1] for d in good])
            for _ in range(3):  # all in the frame of their mean
                mean = x.mean(axis=0)
                x = np.stack([(lambda t, s, o, q=q: s * q @ t.T + o)(*similarity(q, mean)) for q in x])
            mean = x.mean(axis=0)
            fit = np.array([d[2:] for d in good])
            print(f"round {n + 1}: {len(good)} of {len(done)} met; distance left "
                  f"{fit[:, 0].mean():.2f} mm, p95 {fit[:, 1].mean():.2f} mm", flush=True)  # fmt: skip
    flat = (x - mean).reshape(len(x), -1)
    _, s, v = np.linalg.svd(flat, full_matrices=False)
    share = s**2 / (s**2).sum()
    modes = v[:MODES] * s[:MODES, None] / np.sqrt(len(x) - 1)
    # The frame: LPS axes, zero at the middle of the points.
    mean = mean - mean.mean(axis=0)
    np.savez_compressed(
        a.out, mean=mean.astype(np.float32), triangles=triangles.astype(np.int32),
        modes=modes.reshape(-1, *mean.shape).astype(np.float32),
    )  # fmt: skip
    record = {
        "name": "mean lumbar vertebra",
        "source": "SPIDER, T2 SPACE masks, https://doi.org/10.5281/zenodo.10159290",
        "licence": "CC BY 4.0",
        "people": len({d[0].split("-")[0] for d in good}),
        "cases": sorted({d[0].split("-")[0] for d in good}, key=int),
        "shapes": len(good),
        "vertebrae": len(good), "mirrored_copies_included": True, "points": len(mean),
        "modes": MODES, "share_of_spread": [round(float(v), 4) for v in share[:MODES]],
    }  # fmt: skip
    a.out.with_suffix(".json").write_text(json.dumps(record, indent=1) + "\n")
    print("modes hold", round(float(share[:MODES].sum()), 3), a.out.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
