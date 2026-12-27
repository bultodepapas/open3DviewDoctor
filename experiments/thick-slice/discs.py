"""Discs and canal: the spine model's 1 mm map read directly, against what a run makes of it.

    python discs.py <folder of series.py> <out.jsonl> --cases 5 7 --ways now drawn drawn+slices own-grid

Labels are the pipeline's with the spine model (``<case>/sag/spine``), the truth is the thin mask.
``now``: the labels on the slices; between them, how the map departs from the plain fill (vertebrae and
discs; what a run did before this test).
``as-is``: ``drawn`` as the pipeline does it (``model_view_as_is_for``).
``run``: what a run does now: discs and canal as is, vertebrae by departures, the cord by its slices.
``drawn``: between the slices the map itself, read as the labels on the slices were read.
``drawn+slices``: on the slices too the surface runs where the map says; the labels do not change.
``drawn:soften=0.3``: with another blur of the map's steps (mm), ``level=1``: at the level that keeps the
number of voxels of the map instead of one half.
``own-grid``: the map as it is, outside the pipeline.
``edge``: share of the surface, away from the slices, on an edge of the thin scan itself, which no
mask and no model had a part in.
"""

from __future__ import annotations

import argparse
import json
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from outlines import spine_labels, truth_of
from scipy import ndimage
from surfaces import MODEL_MM, compare_same_part, inside_box, table

from trasluz.core.volume import Volume, load_nifti
from trasluz.fuse.own import AS_IS, CANAL, CORD, SHAPED
from trasluz.fuse.view import side_view
from trasluz.mesh import DisplayParameters, build_meshes, signed_volume_mm3
from trasluz.prepare import filled_grid, interpolate_labels, refine_labels, slice_axis_of
from trasluz.prepare.interpolate import to_the_border
from trasluz.prepare.refine import subpixel_distance
from trasluz.verify.image_edges import blur, edge_agreement, surface_points
from trasluz.verify.roundtrip import check_roundtrips, mask_surface


def signed_fields(fine: Volume, grid: Volume, values, soften=0.6, level=0) -> dict[int, tuple]:
    """Per label: a box of ``grid`` and the signed distance (mm) to its outline in the map there."""
    out = {}
    back = np.linalg.inv(grid.affine) @ fine.affine
    there = np.linalg.inv(back)
    boxes = ndimage.find_objects(fine.data.astype(np.int32))
    for v in values:
        box = boxes[v - 1]
        ends = np.stack(np.meshgrid(*[(b.start - 5, b.stop + 5) for b in box], indexing="ij"), -1)
        at = ends.reshape(-1, 3) @ back[:3, :3].T + back[:3, 3]
        lo = np.clip(np.floor(at.min(0)), 0, grid.shape).astype(int)
        hi = np.clip(np.ceil(at.max(0)) + 1, 0, grid.shape).astype(int)
        low = np.array([max(b.start - 8, 0) for b in box])
        part = fine.data[tuple(slice(a, b.stop + 8) for a, b in zip(low, box))] == v
        share = ndimage.gaussian_filter(part.astype(np.float32), soften / np.array(fine.spacing), mode="nearest")
        half = 0.5
        if level:
            count = int(part.sum())
            half = float(np.clip(-np.partition(-share.ravel(), count - 1)[count - 1], 0.3, 0.7))
        ijk = np.meshgrid(*[np.arange(a, b) for a, b in zip(lo, hi)], indexing="ij")
        spots = [sum(there[c, a] * ijk[a] for a in range(3)) + there[c, 3] - low[c] for c in range(3)]
        seen = ndimage.map_coordinates(share, spots, order=1, mode="nearest")
        d = subpixel_distance(seen - half, np.array(grid.spacing), np.ones(3, bool))
        out[v] = tuple(slice(a, b) for a, b in zip(lo, hi)), d
    return out


def drawn(full, labels: Volume, fields: dict, on_slices: bool):
    """``full`` (an ``Interpolated``) with the labels of ``fields`` taken from the map itself."""
    data, near = full.volume.data.copy(), full.outline.data.astype(np.float32)
    axis = slice_axis_of(labels)
    n = data.shape[axis] // labels.shape[axis]
    best, second = (np.full(data.shape, -1e3, np.float32) for _ in range(2))
    won = np.zeros_like(data)
    for v, (box, d) in fields.items():
        better = d > best[box]
        second[box] = np.maximum(second[box], np.minimum(d, best[box]))
        best[box][better] = d[better]
        won[box][better & (d > 0)] = v
    ours = np.isin(data, [0, *fields])
    others = ~ours  # a neighbour that is not ours keeps its voxels
    touching = ndimage.distance_transform_edt(~others, sampling=full.volume.spacing) if others.any() else None
    away = to_the_border(best, second)
    if touching is not None:
        # half a voxel on this side of the border at the least
        away = np.where((best > 0) & (touching <= 2 * max(full.volume.spacing)),
                        np.minimum(away, np.maximum(touching - 0.5 * min(full.volume.spacing), 1e-3)), away)
    layers = np.zeros(data.shape[axis], bool)
    layers[n // 2 :: n] = True
    shape = [1, 1, 1]
    shape[axis] = -1
    measured = layers.reshape(shape)
    change = ours & ~measured
    out = np.where(change, won, data).astype(data.dtype)
    # Away from ours the distance to another structure's outline stays.
    zone = change & (np.abs(best) < 1.5)
    near = np.where(zone, away, near)
    if on_slices:
        agree = ours & measured & (won == data) & (np.abs(best) < 1.5)
        near = np.where(agree, away, near)
    return full.volume.with_data(out), full.outline.with_data(near.astype(np.float16))


def rows_of(job) -> list[dict]:
    root, case, ways, which = job
    here = root / case / "sag"
    image = load_nifti(here / "image.nii.gz")
    image = image.with_data(image.data.astype(np.float32))
    start, parts = spine_labels(here / "spine")
    names = {s["label"]: s["key"] for s in json.loads((here / "spine/structures.json").read_text())["structures"]}
    fine = load_nifti(here / "spine/spine-1mm.nii.gz")
    fine = fine.with_data(np.where(fine.data > 0, fine.data.astype(np.int32) + 100, 0).astype(np.uint8))
    keep = {v for v, p in parts.items() if p != "bones"}
    done = refine_labels(image, start, MODEL_MM, keep=keep)
    show = table(v for v in np.unique(done.labels.data) if v)
    grid = filled_grid(done.labels, 1.0)
    view = side_view(fine, None, np.eye(4), grid)
    present = {int(v) for v in np.unique(done.labels.data)}
    first = {v for v, p in parts.items() if p != "canal" and names[v] != "sacrum"} & present
    full = interpolate_labels(done.labels, target_spacing_mm=1.0, outline=done.outline,
                              model_view=view, model_view_for=first)
    plain = interpolate_labels(done.labels, target_spacing_mm=1.0, outline=done.outline)
    ours = {v for v, p in parts.items() if p in which} & present
    as_is = as_run = None
    if "run" in ways:
        shaped = [v for v in present if v in names and names[v].startswith(SHAPED)]
        canal, cord = (next((v for v in present if names.get(v) == k), None) for k in (CANAL, CORD))
        whole = fine.with_data(np.where(fine.data == cord, canal, fine.data).astype(np.uint8)) if canal and cord else fine
        as_run = interpolate_labels(done.labels, target_spacing_mm=1.0, outline=done.outline,
                                    model_view=side_view(whole, None, np.eye(4), grid),
                                    model_view_for=shaped, model_view_holds={canal: cord} if canal and cord else {},
                                    model_view_as_is_for=[v for v in shaped if names[v].startswith(AS_IS)])
    if "as-is" in ways:
        as_is = interpolate_labels(done.labels, target_spacing_mm=1.0, outline=done.outline,
                                   model_view=view, model_view_for=first | ours, model_view_as_is_for=ours)

    truth = inside_box(truth_of(root, case, "sag"), image)
    at = np.argwhere(truth.data > 0)
    q = np.rint(image.patient_to_index(truth.index_to_patient(at))).astype(int)
    ok = np.all((q >= 0) & (q < image.shape), axis=1)
    mine, theirs = start.data[tuple(q[ok].T)], truth.data[tuple(at[ok].T)]
    goal = {}
    for v in ours:
        kind = theirs > 200 if parts[v] == "discs" else theirs == 100
        count = np.bincount(theirs[(mine == v) & kind])
        if len(count) and count.max() >= 500 and "cord" not in names[v]:
            goal[v] = mask_surface(truth.with_data(truth.data == int(count.argmax())))
    thin = blur(load_nifti(root / case / "thin.nii.gz"))
    axis, rows, reference = slice_axis_of(image), [], {}
    for name in ways:
        if name == "own-grid":
            meshes = build_meshes(fine, table(int(v) for v in np.unique(fine.data) if v), DisplayParameters()).meshes
            gate = {}
        else:
            if name in ("now", "plain", "as-is", "run"):
                got = {"now": full, "plain": plain, "as-is": as_is, "run": as_run}[name]
                volume, outline = got.volume, got.outline
            else:
                kind, _, rest = name.partition(":")
                settings = {k: float(x) for k, x in (q.split("=") for q in rest.split(",") if q)}
                fields = signed_fields(fine, grid, sorted(ours), **settings)
                volume, outline = drawn(full, done.labels, fields, kind.endswith("+slices"))
            meshes = build_meshes(done.labels, show, DisplayParameters(), filled=volume, outline=outline).meshes
            gate = check_roundtrips({k: (m.display, m.structure.label) for k, m in meshes.items()}, done.labels)
        for v in ours:
            mesh = meshes[f"s{v}"].display
            points, normals = surface_points(mesh)
            place = image.patient_to_index(points)[:, axis]
            there = np.abs(place - np.rint(place)) > 0.25
            edge = edge_agreement(thin, points[there], normals[there], blurred=True)
            row = {"case": case, "level": names[v], "group": parts[v], "way": name}
            row["edge"] = edge.on_edge if edge else None
            row["volume"] = signed_volume_mm3(mesh) / 1000
            if v in goal:
                reference.setdefault(v, mesh)
                row |= compare_same_part(mesh, goal[v], reference[v])
            if gate:
                g = gate[f"s{v}"]
                row |= {"gate5": bool(g.passed), "filled": bool(meshes[f"s{v}"].filled)}
            rows.append(row)
        if gate:
            others = [k for k, g in gate.items() if not g.passed]
            print(case, name, "gate 5 refused", others, flush=True)
    return rows


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--cases", nargs="+", required=True)
    p.add_argument("--ways", nargs="+", default=["plain", "now", "drawn", "drawn+slices", "own-grid"])
    p.add_argument("--parts", nargs="+", default=["discs", "canal"])
    p.add_argument("--workers", type=int, default=3)
    a = p.parse_args()
    with Pool(a.workers) as pool:
        jobs = [(a.root, c, a.ways, a.parts) for c in a.cases]
        rows = [r for part in pool.imap(rows_of, jobs) for r in part]
    a.out.write_text("".join(json.dumps(r) + "\n" for r in rows))
    for part in ("discs", "canal"):
        for name in ("canal", "cord") if part == "canal" else ("disc",):
            q = [r for r in rows if r["group"] == part and name in r["level"]]
            now = {(r["case"], r["level"]): r for r in q if r["way"] == "now"}
            for way in a.ways:
                w = [r for r in q if r["way"] == way]
                with_truth = [r for r in w if "mean" in r]
                edge = [r for r in w if r["edge"] is not None and now[r["case"], r["level"]]["edge"] is not None]
                text = f"{name:6s} {way:30s} {len(w):3d}"
                if with_truth:
                    better = sum(r["mean"] < now[r["case"], r["level"]]["mean"] for r in with_truth)
                    text += f"  volume {np.mean([r['volume'] for r in w]):.2f}  error {np.mean([r['mean'] for r in with_truth]):.3f} p95 {np.mean([r['p95'] for r in with_truth]):.3f} better than now {better}/{len(with_truth)}"
                if edge:
                    better = sum(r["edge"] > now[r["case"], r["level"]]["edge"] for r in edge)
                    text += f"  edge {np.mean([r['edge'] for r in edge]):.3f} better {better}/{len(edge)}"
                text += f"  refused {sum(r.get('gate5') is False for r in w)} stepped {sum(r.get('filled') is False for r in w)}"
                print(text)


if __name__ == "__main__":
    main()
