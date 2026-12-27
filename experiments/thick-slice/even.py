"""Do muscles come nearer to the reference when their outlines are evened out by less than half a pixel?

    python even.py <folder of series.py> <out.jsonl> --cases 5 7 ... [--most 0 0.3 0.5]

The way of a run: labels made from filled-in images (``cubic`` of ``stepped.py``), outlines on the edges of
the image, filled between the slices, surface. Before the filling, the outline on each slice is drawn towards
a straight line through its neighbours (``across.py``), by at most ``--most`` pixels, and never past the centre
of a pixel: the labels on the slices stay as they are. The surface is compared in 3D with that of the same
model in the thin scan. ``ripple``: mean angle in degrees between the normals of the surface and of the same
surface averaged over 6 mm, a measure of ridges. ``--most -1`` leaves out the step before: the outlines are
then not moved to the edges of the image. Give it last.
"""

from __future__ import annotations

import argparse
import json
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from scipy import ndimage
from scipy.spatial import cKDTree

from trasluz.core.structures import StructureTable
from trasluz.core.volume import Volume, load_nifti
from trasluz.mesh import DisplayParameters, build_meshes
from trasluz.mesh.distance import distance_to_surface, surface_samples
from trasluz.prepare import interpolate_labels, refine_labels
from trasluz.prepare.interpolate import _signed_distance
from trasluz.verify.image_edges import surface_points
from trasluz.verify.roundtrip import check_roundtrips, mask_surface

PARTS = ("autochthon", "iliopsoas")


def evened(labels: Volume, outline: Volume, values, most_pixels: float) -> Volume:
    """``outline`` (how far each pixel is from the outline next to it) with the outlines evened out."""
    axis = int(np.argmax(labels.spacing))
    pitch = [s for a, s in enumerate(labels.spacing) if a != axis]
    data, near = (np.moveaxis(v.data, axis, 2) for v in (labels, outline))
    out, most = np.array(near, np.float32), most_pixels * min(pitch)
    for v in values:
        mask = data == v
        held = np.flatnonzero(mask.any((0, 1)))
        d = {k: _signed_distance(mask[..., k], pitch, 15.0, near[..., k].astype(np.float32)) for k in held}
        for k in held:
            beside = [q for q in (k - 1, k + 1) if q in d]
            if len(beside) < 2:
                continue
            move = np.clip((d[beside[0]] + d[beside[1]] - 2 * d[k]) / 4, -most, most)
            m = mask[..., k]
            # The pixels along the outline, on both sides; another structure's outline is left alone.
            ring = (ndimage.binary_dilation(m) & ~m & (data[..., k] == 0)) | (m & ndimage.binary_dilation(~m))
            new = np.where(m, d[k] + move, -(d[k] + move))
            out[..., k][ring] = np.maximum(new, 0.05 * min(pitch))[ring]
    return outline.with_data(np.moveaxis(out, 2, axis).astype(outline.data.dtype))


def ripple(mesh) -> float:
    points, normals = surface_points(mesh)
    pick = np.random.default_rng(0).choice(len(points), min(len(points), 20000), replace=False)
    points, normals = points[pick], normals[pick]
    groups = cKDTree(points).query_ball_point(points[:4000], 6.0)
    mean = np.array([normals[g].mean(0) for g in groups])
    mean /= np.linalg.norm(mean, axis=1, keepdims=True) + 1e-9
    return float(np.degrees(np.arccos(np.clip((mean * normals[:4000]).sum(1), -1, 1))).mean())


def rows_of(job) -> list[dict]:
    root, case, amounts = job
    folder = root / case / "sag"
    image = load_nifti(folder / "image.nii.gz")
    image = image.with_data(image.data.astype(np.float32))
    axis = int(np.argmax(image.spacing))
    table = StructureTable.load(folder / "cubic/structures.json")
    fine = load_nifti(folder / "cubic/labels.nii.gz")
    n = fine.shape[axis] // image.shape[axis]
    labels = image.with_data(np.ascontiguousarray(np.take(fine.data, np.arange(n // 2, fine.shape[axis], n), axis)).astype(np.uint8))
    done = refine_labels(image, labels, 1.5)
    muscles = {s.key: s.label for s in table.structures if s.key.startswith(PARTS) and np.any(labels.data == s.label)}
    thin = load_nifti(root / case / "thin-model/labels.nii.gz")
    numbers = {s.key: s.label for s in StructureTable.load(root / case / "thin-model/structures.json").structures}
    goal = {k: mask_surface(thin.with_data(thin.data == numbers[k])) for k in muscles if k in numbers}
    kept = refine_labels(image, labels, 1.5, keep=set(muscles.values()))
    only = done.labels.with_data(np.where(np.isin(done.labels.data, list(muscles.values())), done.labels.data, 0).astype(np.uint8))

    def inside(points: np.ndarray) -> np.ndarray:
        at = image.patient_to_index(points)
        room = 6.0 / np.array(image.spacing)
        return np.all((at > room) & (at < np.array(image.shape) - 1 - room), axis=1)

    rows = []
    for most in amounts:
        if most < 0:  # the outlines as the model drew them, not moved to the edges of the image
            only = kept.labels.with_data(np.where(np.isin(kept.labels.data, list(muscles.values())), kept.labels.data, 0).astype(np.uint8))
        outline = kept.outline if most < 0 else done.outline if most == 0 else evened(only, done.outline, muscles.values(), most)
        full = interpolate_labels(only, target_spacing_mm=1.0, outline=outline)
        made = build_meshes(only, table, DisplayParameters(model_resolution_mm=1.5), filled=full.volume, outline=full.outline).meshes
        gate = check_roundtrips({k: (m.display, m.structure.label) for k, m in made.items()}, only)
        for key, want in goal.items():
            mesh, found = made[key].display, []
            for a, b in ((mesh, want), (want, mesh)):
                points, _ = surface_samples(a, 2.0)
                points = points[inside(points)]
                points = points[np.random.default_rng(0).choice(len(points), min(len(points), 20000), replace=False)]
                found.append(distance_to_surface(points, b))
            rows.append({"case": case, "key": key, "most": most, "error": float(np.mean([f.mean() for f in found])),
                         "middle": float(np.mean([np.median(f) for f in found])), "gate5": bool(gate[key].passed),
                         "filled": bool(made[key].filled), "ripple": ripple(mesh)})
    return rows


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--cases", nargs="+", required=True)
    p.add_argument("--most", type=float, nargs="+", default=[0, 0.3, 0.5])
    p.add_argument("--workers", type=int, default=3)
    a = p.parse_args()
    with Pool(a.workers) as pool:
        rows = [r for part in pool.imap(rows_of, [(a.root, c, a.most) for c in a.cases]) for r in part]
    a.out.write_text("".join(json.dumps(r) + "\n" for r in rows))
    base = {(r["case"], r["key"]): r for r in rows if r["most"] == a.most[0]}
    for part in PARTS:
        for most in a.most:
            q = [r for r in rows if r["most"] == most and r["key"].startswith(part)]
            better = sum(r["error"] < base[r["case"], r["key"]]["error"] for r in q)
            print(f"{part:11s} at most {most:.1f} pixels  {len(q):3d}  error {np.mean([r['error'] for r in q]):.3f}"
                  f"  median {np.mean([r['middle'] for r in q]):.3f}  better {better}  ripple {np.mean([r['ripple'] for r in q]):.2f}"
                  f"  gate 5 refused {sum(not r['gate5'] for r in q)}"
                  f"  stepped {sum(not r['filled'] for r in q)}")


if __name__ == "__main__":
    main()
