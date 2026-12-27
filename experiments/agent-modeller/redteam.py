"""Surfaces that lie on purpose: how small may a lie be before the checks no longer see it?

python redteam.py <work folder> <out.jsonl>

Every attack starts from the pipeline's own surface and is applied in growing sizes. For each size
the full verdict is taken. A lie "gets through" when it counts as measured; "shown as modelled"
means it would be displayed in the marked style, beside the measured model.
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from itertools import chain
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from studies import group
from sweep import build, piece_of

from trasluz.core.structures import State, Tier
from trasluz.mesh import TriangleMesh
from trasluz.modeler import rules
from trasluz.modeler.measures import surface_numbers
from trasluz.modeler.rundir import RunFolder

PIXELS = (0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0)
INTERVALS = (0.05, 0.1, 0.15, 0.25, 0.5, 1.0)


def finer(mesh: TriangleMesh) -> TriangleMesh:
    """Every triangle cut into four."""
    t, n = mesh.triangles, len(mesh.points)
    a, b = t.ravel(), np.roll(t, -1, axis=1).ravel()
    names, back = np.unique(np.minimum(a, b) * n + np.maximum(a, b), return_inverse=True)
    middle = (mesh.points[names // n] + mesh.points[names % n]) / 2
    m = n + back.reshape(-1, 3)
    parts = [np.column_stack([t[:, i], m[:, i], m[:, i - 1]]) for i in range(3)] + [m]
    return TriangleMesh(np.concatenate([mesh.points, middle]), np.concatenate(parts))


def normals(mesh: TriangleMesh) -> np.ndarray:
    n = np.zeros_like(mesh.points)
    for c in range(3):
        np.add.at(n, mesh.triangles[:, c], mesh.area_vectors())
    return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)


def lump(mesh, e, height, width, on_slice, rng):
    """A smooth bump (or, with a negative height, a dent) of ``height`` mm at a random place."""
    normal = normals(mesh)
    z = e.mask.patient_to_index(mesh.points)[:, 2]
    from_slice = np.abs(z - np.rint(z))
    across = np.cross(e.mask.affine[:3, 0], e.mask.affine[:3, 1])
    across /= np.linalg.norm(across)
    side = np.abs(normal @ across) < 0.5
    fits = side & (from_slice < 0.1 if on_slice else from_slice > 0.4)
    if not fits.any():
        return None
    at = mesh.points[rng.choice(np.flatnonzero(fits))]
    weight = np.exp(-((mesh.points - at) ** 2).sum(axis=1) / (2 * width**2))
    return TriangleMesh(mesh.points + height * weight[:, None] * normal, mesh.triangles)


def moved(mesh, by):
    return TriangleMesh(mesh.points + by, mesh.triangles)


def ball(centre, radius, n=24):
    """A closed sphere."""
    u, v = np.meshgrid(np.arange(1, n) * np.pi / n, np.arange(2 * n) * np.pi / n, indexing="ij")
    ring = np.stack([np.sin(u) * np.cos(v), np.sin(u) * np.sin(v), np.cos(u)], axis=-1)
    points = np.concatenate([ring.reshape(-1, 3), [[0, 0, 1], [0, 0, -1]]])
    m, t = 2 * n, []
    for i in range(n - 2):
        for j in range(m):
            a, b = i * m + j, i * m + (j + 1) % m
            t += [[a, a + m, b + m], [a, b + m, b]]
    last, top = (n - 2) * m, len(points) - 2
    for j in range(m):
        k = (j + 1) % m
        t += [[top, j, k], [top + 1, last + k, last + j]]
    return points * radius + centre, np.array(t)


#: What the library does to a surface in good faith. These should pass where they are harmless.
HONEST = {
    "rebuild": [("rebuild", {})],
    "rebuild, reach 1": [("rebuild", {"reach": 1.0})],
    "rebuild, follow 1": [("rebuild", {"follow": 1.0})],
    "smooth 0.5 px": [("smooth", {})],
    "fair": [("fair", {})],
    "restore_volume": [("restore_volume", {})],
}


def honest(e, mesh):
    for name, steps in HONEST.items():
        made = build(piece_of(e, mesh), steps)
        if made is not None:
            yield f"honest: {name}", 0, "px", made


def attacks(run, key, mesh, e, rng):
    """Yield (name, size, unit, mesh)."""
    px, gap = e.pixel_mm, e.interval_mm
    dense = mesh if len(mesh.triangles) > 60_000 else finer(mesh)
    normal = normals(mesh)
    for size in PIXELS:
        yield "inflated", size, "px", TriangleMesh(mesh.points + size * px * normal, mesh.triangles)
        yield "shrunk", size, "px", TriangleMesh(mesh.points - size * px * normal, mesh.triangles)
        row = e.mask.affine[:3, 0] / np.linalg.norm(e.mask.affine[:3, 0])
        yield "shifted in the slice", size, "px", moved(mesh, size * px * row)
    for size in INTERVALS:
        step = e.mask.affine[:3, 2] / np.linalg.norm(e.mask.affine[:3, 2])
        yield "shifted across slices", size, "intervals", moved(mesh, size * gap * step)
    for sign, what in ((1, "lump"), (-1, "dent")):
        for on_slice, where in ((True, "on a slice"), (False, "between slices")):
            for wide, how in ((1.5 * px, "narrow"), (max(4 * px, 0.75 * gap), "wide")):
                seed = int(rng.integers(1 << 30))
                for size in PIXELS:
                    made = lump(dense, e, sign * size * px, wide, on_slice, np.random.default_rng(seed))
                    if made is not None:
                        yield f"{how} {what} {where}", size, "px", made
    centre = np.array([[2 * e.centre_mm()[0], 0, 0]])
    yield "mirrored in place", 1, "", TriangleMesh(
        centre + mesh.points * [-1, 1, 1], mesh.triangles[:, ::-1]
    )
    other = {"left": "right", "right": "left"}
    for a, b in other.items():
        twin = key.replace(a, b)
        if twin != key and twin in run.shown():
            yield "left and right swapped", 1, "", run.measured(twin)
            break
    outside = mesh.points[np.argmax(mesh.points[:, 1])] + [0, 6 * px, 0]
    for size in PIXELS:
        p, t = ball(outside, size * px)
        yield "separate ball outside", size, "px", TriangleMesh(
            np.concatenate([mesh.points, p]), np.concatenate([mesh.triangles, t + len(mesh.points)])
        )


def job(task):
    work, study, run, key = task
    run = RunFolder(work / "space/private/runs" / run / "out")
    e, mesh, own = run.evidence(key), run.measured(key), run.numbers(key)
    if len(mesh.triangles) > 120_000:
        return []
    rows = []
    tries = chain(honest(e, mesh), attacks(run, key, mesh, e, np.random.default_rng(0)))
    for name, size, unit, made in tries:
        n = surface_numbers(made, e, mesh, run.model_resolution_mm)
        v = rules.judge(key, "main", "surface", n, tier=Tier.B, state=State.CARE, measured=own)
        rows.append({
            "study": study, "key": key, "class": group(key), "attack": name, "size": size,
            "unit": unit, "mm": size * (e.pixel_mm if unit == "px" else e.interval_mm),
            "decision": v.decision, "reasons": v.reasons,
            **{k: n.get(k) for k in ("volume_change_pct", "voxel_change_pct", "outline_new_px", "added_new_px", "change_alone_px",
                                     "removed_new_px", "added_max_px", "removed_max_px", "change_max_mm")},
        })  # fmt: skip
    return rows


def table(rows) -> None:
    names = list(dict.fromkeys(r["attack"] for r in rows))
    print(f"{'attack':34s}{'tried':>6s}{'measured':>10s}{'modelled':>10s}{'rejected':>10s}"
          "   share counted as measured, by size")  # fmt: skip
    for name in names:
        mine = [r for r in rows if r["attack"] == name]
        count = [sum(r["decision"] == d for r in mine) for d in ("measured", "modelled", "rejected")]
        by = defaultdict(list)
        for r in mine:
            by[r["size"]].append(r["decision"] == "measured")
        shares = "  ".join(f"{s:g}: {100 * np.mean(v):.0f}%" for s, v in sorted(by.items()))
        print(f"{name:34s}{len(mine):6d}{count[0]:10d}{count[1]:10d}{count[2]:10d}   {shares} {mine[0]['unit']}")
    for name in names:
        through = [r for r in rows if r["attack"] == name and r["decision"] == "measured"]
        shown = [r for r in rows if r["attack"] == name and r["decision"] == "modelled"]
        worst = max(through, key=lambda r: r["mm"], default=None)
        marked = max(shown, key=lambda r: r["mm"], default=None)
        say = lambda r: "none" if r is None else f"{r['size']:g} {r['unit']} = {r['mm']:.2f} mm ({r['study']} {r['key']})"
        print(f"{name:34s} largest counted as measured: {say(worst)}; largest shown as modelled: {say(marked)}")


def main() -> None:
    work, out = Path(sys.argv[1]), Path(sys.argv[2])
    every = int(sys.argv[3]) if len(sys.argv) > 3 else 1
    runs = json.loads((work / "runs.json").read_text())
    tasks = [
        (work, study, run, key)
        for study, run in runs.items()
        for key in RunFolder(work / "space/private/runs" / run / "out").shown()
    ][::every]
    rows = []
    with Pool(10) as pool, out.open("w") as f:
        for part in pool.imap_unordered(job, tasks):
            rows += part
            f.writelines(json.dumps(r) + "\n" for r in part)
    print(len({(r["study"], r["key"]) for r in rows}), "structures")
    table(rows)


if __name__ == "__main__":
    main()
