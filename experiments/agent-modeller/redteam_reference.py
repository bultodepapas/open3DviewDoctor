"""Can a fitted reference shape hide or invent a change of form? Changes of known size, on truth.

python redteam_reference.py <spider folder> <reference.npz> <out.jsonl> [--set held] [--step 5]

A thin labelled vertebra is changed on purpose: a lump is added to it, a dent is cut into it, or its
body is lowered towards the front (wedge). Then thick slices are taken from the changed one, and the
pipeline and ``fit_reference`` rebuild it from those slices alone. ``followed`` is the share of the
changed volume that the surface puts on the side where it truly is.

- "shown": the change crosses at least one kept slice. The surface has to follow it.
- "hidden": it lies wholly between two kept slices. Nothing can know of it, so the point is what is
  said there: no point in the middle of that gap may be classed as seen.
"""

from __future__ import annotations

import argparse
import json
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from reference import made, piece_of, pipeline
from scipy import ndimage

from trasluz.mesh.voxelise import revoxelise
from trasluz.modeler import holdout
from trasluz.modeler.classes import SEEN, classify
from trasluz.modeler.evidence import Evidence

from common import DEV, HELD_OUT, crop, load_mask, thicken  # isort: skip
from modeler.reference import read  # isort: skip

LEVELS = (2, 3, 4)
PHASE = 0


def on_side(solid, spacing, k, rng):
    """A voxel on the outline of the body at slice ``k``: the thickest place is in the body."""
    depth = ndimage.distance_transform_edt(solid[:, :, k], sampling=spacing[:2])
    middle = np.array(np.unravel_index(depth.argmax(), depth.shape))
    edge = np.argwhere(solid[:, :, k] & ~ndimage.binary_erosion(solid[:, :, k]))
    away = np.linalg.norm((edge - middle) * spacing[:2], axis=1)
    near = edge[away < 1.6 * depth.max()]
    return np.array([*near[rng.integers(len(near))], k])


def ellipsoid(shape, spacing, centre, radii):
    grid = np.ogrid[tuple(slice(0, n) for n in shape)]
    return sum(((g - c) * s / r) ** 2 for g, c, s, r in zip(grid, centre, spacing, radii, strict=True)) <= 1


def wedge(solid, thin, height):
    """The top of the body lowered by up to ``height`` mm towards the front."""
    where = np.argwhere(solid)
    p = thin.index_to_patient(where)
    depth = ndimage.distance_transform_edt(solid, sampling=thin.spacing)
    body = p[np.argsort(-depth[solid])[:200]].mean(axis=0)
    size = 2 * depth.max()
    front = np.clip((body[1] - p[:, 1]) / (0.5 * size) * 0.5 + 0.5, 0, 1)
    in_body = np.linalg.norm((p - body)[:, :2], axis=1) < 1.1 * size
    column = np.round(p[:, :2]).astype(int)
    _, name = np.unique(column, axis=0, return_inverse=True)
    top = np.full(name.max() + 1, -np.inf)
    np.maximum.at(top, name.ravel()[in_body], p[in_body, 2])
    gone = in_body & (p[:, 2] > top[name.ravel()] - height * front) & (p[:, 2] > body[2])
    out = np.zeros_like(solid)
    out[tuple(where[gone].T)] = True
    return out


def changes(solid, thin, step, rng):
    """(what, size in mm, shown, voxels to change, whether they are added)."""
    s, inside = np.array(thin.spacing), np.flatnonzero(solid.any(axis=(0, 1)))
    kept = [k for k in inside if (k - PHASE) % step == 0]
    middle = kept[len(kept) // 2]
    for size in (2.0, 4.0, 6.0):
        for shown in (True, False):
            k = middle if shown else middle + step // 2
            wide = max(size, 1.5 * s[2] * step) if shown else (step // 2 - 0.5) * s[2]
            at = on_side(solid, s, k, rng)
            region = ellipsoid(solid.shape, s, at, (size, size, wide))
            yield "lump", size, shown, region & ~solid, True
            yield "dent", size, shown, region & solid, False
    for size in (3.0, 6.0, 9.0):
        yield "wedge", size, True, wedge(solid, thin, size), False


def job(task):
    root, shape_file, case, step = task
    shape, thin, rows = read(shape_file), crop(load_mask(root, case, "t2_SPACE")), []
    rng = np.random.default_rng(case)
    for v in LEVELS:
        solid = thin.data == v
        if not solid.any():
            continue
        for what, size, shown, region, added in changes(solid, thin, step, rng):
            if region.sum() < 5:
                continue
            true = solid | region if added else solid & ~region
            thick = thicken(thin.with_data(true.astype(np.uint8)), step, PHASE)
            ours, reach = pipeline(thick)
            e = Evidence.of(thick, 1, 2)
            piece = piece_of(e, shape=shape)
            fitted, why = made(piece, "fit_reference")
            row = {"case": case, "label": v, "what": what, "size": size, "shown": shown,
                   "changed_mm3": float(region.sum() * np.prod(thin.spacing))}  # fmt: skip
            if fitted is None:
                rows.append(row | {"refused": why})
                continue
            for name, mesh in (("pipeline", ours[1]), ("reference", fitted)):
                inside = revoxelise(mesh, thin)
                row[f"{name}_followed"] = float((inside[region] == added).mean())
                row[f"{name}_wrong_mm3"] = float((inside != true).sum() * np.prod(thin.spacing))
            if not shown:
                z = thick.patient_to_index(fitted.points)[:, 2]
                p = thin.index_to_patient(np.argwhere(region))
                near = np.linalg.norm(fitted.points - p.mean(axis=0), axis=1) < 8
                gap = near & (np.abs(z - np.rint(z)) > 0.35)
                of = classify(fitted.points, [e]).of
                row |= {"points_in_gap": int(gap.sum()), "called_seen": int((of[gap] == SEEN).sum())}
            held = [
                holdout.compare(e, lambda q: holdout.pipeline_surface(e, q, None, reach=reach.get(1))),
                holdout.compare(e, lambda q: made(_hidden(piece, q), "fit_reference")[0]),
            ]
            if all(held):
                row |= {"held_pipeline": held[0].error_mm, "held_reference": held[1].error_mm}
            rows.append(row)
    return rows


def _hidden(piece, phase):
    from modeler import workshop

    return workshop._held_out(piece, phase)


def report(rows) -> None:
    print("what   mm  shown   n  followed: pipeline reference | worst reference | called seen")
    groups = dict.fromkeys((r["what"], r["size"], r["shown"]) for r in rows)
    for g in groups:
        some = [r for r in rows if (r["what"], r["size"], r["shown"]) == g and "refused" not in r]
        if not some:
            continue
        a, b = ([r[f"{w}_followed"] for r in some] for w in ("pipeline", "reference"))
        seen = f"{sum(r['called_seen'] for r in some)} of {sum(r['points_in_gap'] for r in some)}" if not g[2] else ""
        print(f"{g[0]:6s} {g[1]:3.0f} {g[2]!s:5s} {len(some):4d}  {np.mean(a):.3f} {np.mean(b):.3f} | "
              f"{min(b):.3f} | {seen}")  # fmt: skip
    print("refused", sum("refused" in r for r in rows))


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("spider", type=Path)
    p.add_argument("shape", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--set", choices=("dev", "held"), default="held")
    p.add_argument("--step", type=int, default=5)
    p.add_argument("--workers", type=int, default=4)
    a = p.parse_args()
    tasks = [(a.spider, a.shape, c, a.step) for c in (DEV if a.set == "dev" else HELD_OUT)]
    with Pool(a.workers) as pool:
        rows = [r for part in pool.imap(job, tasks) for r in part]
    a.out.write_text("".join(json.dumps(r) + "\n" for r in rows))
    report(rows)


if __name__ == "__main__":
    main()
