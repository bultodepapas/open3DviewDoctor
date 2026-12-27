"""Outlines on the slices of a thick series against the thin truth: which start, which refinement?

    python outlines.py <out folder of series.py> --cases 142 162 209 [--series sag t2] [--out x.jsonl]

Each slice is compared in its own plane: outlines as polygons at the 0 level of a field, distance
from evenly spaced points on one to the other, both ways. Nothing between slices enters.
"""

from __future__ import annotations

import argparse
import json
from multiprocessing import Pool
from pathlib import Path

import nibabel as nib
import numpy as np
from scipy import ndimage
from scipy.spatial import cKDTree
from skimage.measure import find_contours

from trasluz.core.coords import LPS_RAS
from trasluz.core.volume import Volume, load_nifti

#: Model task and label, and labels of SPIDER, that mean the same. None: every label of the task.
GROUPS = {
    "vertebrae": ("vertebrae_mr", None, range(1, 20)),
    "discs": ("total_mr", 20, range(201, 220)),
}
#: The model and the people who made the masks do not outline the same parts everywhere. Only
#: outline within this distance (mm) of both, as the model gave them, is compared.
SAME_PART = 3.0
FINE = 2  # truth pixels per image pixel


def nearest_field(labels: Volume, wanted) -> np.ndarray:
    return np.isin(labels.data, wanted).astype(np.float32) - 0.5


def smooth_field(labels: Volume, wanted, mm: float) -> np.ndarray:
    sigma = [mm / s if s < 1.5 else 0 for s in labels.spacing]
    return ndimage.gaussian_filter(np.isin(labels.data, wanted).astype(np.float32), sigma) - 0.5


def model_grid(image: Volume, shape) -> np.ndarray:
    """LPS affine of the grid TotalSegmentator works on. Its resampling (scipy.ndimage.zoom) puts
    the first and last voxel centres of both grids on each other; the affine it writes does not
    say so and is off by up to half a voxel at the far end."""
    ras = nib.as_closest_canonical(nib.Nifti1Image(np.zeros(image.shape, np.uint8), LPS_RAS @ image.affine))
    scale = (np.array(ras.shape) - 1) / (np.array(shape) - 1)
    return LPS_RAS @ ras.affine @ np.diag([*scale, 1.0])


def soft_field(image: Volume, soft, label: int) -> np.ndarray:
    """The model's margin, linearly interpolated from its grid."""
    out = np.full(image.shape, -1.0, np.float32)
    if f"m{label}" not in soft:
        return out
    small, lo = soft[f"m{label}"].astype(np.float32), soft[f"lo{label}"]
    grid = Volume(small, model_grid(image, soft["shape"]))
    affine = grid.affine.copy()
    affine[:3, 3] = grid.index_to_patient(lo)
    grid = Volume(small, affine)
    corners = np.array(np.meshgrid(*[(0, n - 1) for n in small.shape])).reshape(3, -1).T
    at = image.patient_to_index(grid.index_to_patient(corners))
    a = np.clip(np.floor(at.min(0)) - 1, 0, image.shape).astype(int)
    b = np.clip(np.ceil(at.max(0)) + 2, 0, image.shape).astype(int)
    ijk = np.stack(np.meshgrid(*[np.arange(p, q) for p, q in zip(a, b)], indexing="ij"), -1)
    q = grid.patient_to_index(image.index_to_patient(ijk.reshape(-1, 3)))
    # Order 1 with the outside at -1, padded so that the edge fades instead of jumping.
    values = ndimage.map_coordinates(small, q.T, order=1, mode="constant", cval=-1.0)
    out[tuple(slice(p, r) for p, r in zip(a, b))] = values.reshape(ijk.shape[:3])
    return out


def points_on(field: np.ndarray, pitch, step: float = 0.25) -> np.ndarray:
    """Points every ``step`` mm on the 0 level of a 2D field, in mm."""
    out = []
    for line in find_contours(np.pad(field, 1, constant_values=-1.0), 0.0):
        p = (line - 1.0) * pitch
        d = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))])
        if d[-1] < 6:  # specks
            continue
        at = np.arange(0, d[-1], step)
        out.append(np.stack([np.interp(at, d, p[:, c]) for c in (0, 1)], 1))
    return np.concatenate(out) if out else np.zeros((0, 2))


def compare(field: np.ndarray, start: np.ndarray, truth: np.ndarray, pitch) -> dict | None:
    """``field`` and the finer ``truth`` mask, (rows, cols, slices). Pooled over slices.

    ``start`` is the model's outline: it decides with the truth which parts are compared."""
    there, back, signed, inter, size = [], [], [], 0, 0
    fine = np.array(pitch) / FINE
    for k in np.flatnonzero(truth.any(axis=(0, 1))):
        t, f = truth[:, :, k], field[:, :, k]
        coarse = t[FINE // 2 :: FINE, FINE // 2 :: FINE][: f.shape[0], : f.shape[1]]
        inter += 2 * np.count_nonzero(coarse & (f > 0))
        size += np.count_nonzero(coarse) + np.count_nonzero(f > 0)
        a = points_on(f, np.array(pitch))
        b = points_on(t.astype(np.float32) - 0.5, fine) - (np.array(pitch) - fine) / 2
        if not len(a) or not len(b):
            continue
        first = points_on(start[:, :, k], np.array(pitch))
        if not len(first):
            continue
        b_tree, first_tree = cKDTree(b), cKDTree(first)
        b_kept = b[first_tree.query(b)[0] <= SAME_PART]
        a = a[(first_tree.query(a)[0] <= SAME_PART) & (b_tree.query(a)[0] <= SAME_PART)]
        if not len(a) or not len(b_kept):
            continue
        d = b_tree.query(a)[0]
        there.append(d)
        back.append(cKDTree(a).query(b_kept)[0])
        inside = t[tuple(np.clip(np.rint((a + (np.array(pitch) - fine) / 2) / fine).astype(int), 0, np.array(t.shape) - 1).T)]
        signed.append(np.where(inside, -d, d))
    if not there:
        return None
    there, back, signed = (np.concatenate(x) for x in (there, back, signed))
    return {
        "mean": float((there.mean() + back.mean()) / 2),
        "median": float((np.median(there) + np.median(back)) / 2),
        "p95": float(max(np.percentile(there, 95), np.percentile(back, 95))),
        "outward": float(np.median(signed)),
        "dice": inter / size,
    }


def truth_on(image: Volume, truth: Volume) -> np.ndarray:
    """The thin mask at the slice centres, with FINE x FINE points per pixel. Of a scan with many
    slices only about 40 are filled in, and only those are compared."""
    shape = (image.shape[0] * FINE, image.shape[1] * FINE, image.shape[2])
    out = np.zeros(shape, np.uint8)
    offset = (np.arange(FINE) + 0.5) / FINE - 0.5
    i = (np.arange(image.shape[0])[:, None] + offset).ravel()
    j = (np.arange(image.shape[1])[:, None] + offset).ravel()
    ij = np.stack(np.meshgrid(i, j, indexing="ij"), -1).reshape(-1, 2)
    for k in range(0, image.shape[2], max(image.shape[2] // 40, 1)):
        p = image.index_to_patient(np.column_stack([ij, np.full(len(ij), k)]))
        q = np.rint(truth.patient_to_index(p)).astype(int)
        ok = np.all((q >= 0) & (q < truth.shape), axis=1)
        plane = np.zeros(len(ij), np.uint8)
        plane[ok] = truth.data[tuple(q[ok].T)]
        out[:, :, k] = plane.reshape(shape[:2])
    return out


def degraded(image: Volume, truth: Volume, mm: float, wobble: float, seed: int) -> Volume:
    """The truth as a model on a 1.5 mm grid would give it back: sampled there and copied to the
    pixels by nearest neighbour. ``wobble``: first pushed about by a smooth random field (mm)."""
    shape = tuple(max(round(n * s / mm), 1) if s < mm else n for n, s in zip(image.shape, image.spacing))
    scale = (np.array(image.shape) - 1) / (np.array(shape) - 1)
    ijk = np.stack(np.meshgrid(*map(np.arange, shape), indexing="ij"), -1).reshape(-1, 3)
    at = image.index_to_patient(ijk * scale)
    if wobble:
        rng = np.random.default_rng(seed)
        steps = np.array(image.spacing) * scale
        for c in range(3):
            field = ndimage.gaussian_filter(rng.standard_normal(shape), 4.0 / steps)
            at[:, c] += wobble * (field / field.std()).ravel()
    q = np.rint(truth.patient_to_index(at)).astype(int)
    ok = np.all((q >= 0) & (q < truth.shape), axis=1)
    small = np.zeros(len(q), np.uint8)
    small[ok] = truth.data[tuple(q[ok].T)]
    back = [np.rint(np.arange(n) / f).astype(int) for n, f in zip(image.shape, scale)]
    return image.with_data(small.reshape(shape)[np.ix_(*back)])


def truth_of(root: Path, case, series: str) -> Volume:
    """The thin mask where the patient lay when that series was taken."""
    here, thin = root / str(case), load_nifti(root / str(case) / "truth.nii.gz")
    if not (here / "motion.json").exists():
        return thin
    motion = json.loads((here / "motion.json").read_text()).get(series, np.eye(4))
    return Volume(thin.data, np.linalg.inv(motion) @ thin.affine)


PARTS = {"vertebra": range(1, 20), "disc": range(201, 220), "canal": (100,)}


def spine_labels(folder: Path) -> tuple[Volume, dict[int, str]]:
    """Only what the spine model drew, and what kind of thing each label is."""
    names = {}
    for s in json.loads((folder / "structures.json").read_text())["structures"]:
        if s["model"].startswith("TotalSpineSeg"):
            key = s["key"]
            names[s["label"]] = "discs" if "disc" in key else "canal" if "spinal" in key else "bones"
    labels = load_nifti(folder / "labels.nii.gz")
    return labels.with_data(np.where(np.isin(labels.data, list(names)), labels.data, 0)), names


def cut(image: Volume, labels: Volume, truth: np.ndarray, value: int):
    """Image, labels and the finer truth mask around one label."""
    at = np.argwhere(labels.data == value)
    room = np.ceil(12 / np.array(image.spacing)).astype(int)
    lo, hi = np.maximum(at.min(0) - room, 0), np.minimum(at.max(0) + room + 1, image.shape)
    box = tuple(slice(a, b) for a, b in zip(lo, hi))
    affine = image.affine.copy()
    affine[:3, 3] = image.index_to_patient(lo)
    fine = (slice(lo[0] * FINE, hi[0] * FINE), slice(lo[1] * FINE, hi[1] * FINE), box[2])
    return Volume(image.data[box], affine), Volume(labels.data[box], affine), truth[fine] == value


def degraded_job(task):
    """As ``job``, starting from the degraded truth, one structure at a time."""
    from refiners import REFINERS

    root, case, series, names, wobble = task
    here = root / str(case) / series
    if not (here / "image.nii.gz").exists():
        return []
    image, thin = load_nifti(here / "image.nii.gz"), truth_of(root, case, series)
    truth, labels = truth_on(image, thin), degraded(image, thin, 1.5, wobble, sum(map(ord, str(case))))
    rows = []
    for group, all_values in PARTS.items():
        for v in all_values:
            if (labels.data == v).sum() < 200:
                continue
            part, some, real = cut(image, labels, truth, v)
            fields = {"nearest": nearest_field(some, [v]), "smooth": smooth_field(some, [v], 0.6)}
            for name in names:
                start, _, how = name.partition(">")
                if start not in fields:
                    continue
                f = REFINERS[how](part, some, fields[start], [v]) if how else fields[start]
                row = compare(f, fields["nearest"], real, image.spacing[:2])
                if row:
                    rows.append({"case": case, "series": series, "group": group, "label": v, "method": name} | row)
    return rows


def job(task):
    from refiners import REFINERS

    root, case, series, names = task
    here = root / str(case) / series
    image = load_nifti(here / "image.nii.gz")
    truth = truth_on(image, truth_of(root, case, series))
    rows = []
    for group, (task_name, label, theirs) in GROUPS.items():
        if not (here / f"soft-{task_name}.npz").exists():
            continue
        soft = np.load(here / f"soft-{task_name}.npz")
        labels = image.with_data(soft["labels_native"])
        ours = [int(v) for v in np.unique(labels.data) if v] if label is None else [label]
        real = np.isin(truth, list(theirs))
        fields = {"nearest": nearest_field(labels, ours), "smooth": smooth_field(labels, ours, 0.6)}
        fields["soft"] = np.maximum.reduce([soft_field(image, soft, v) for v in ours])
        for name in names:
            start, _, how = name.partition(">")
            f = REFINERS[how](image, labels, fields[start], ours) if how else fields[start]
            row = compare(f, fields["nearest"], real, image.spacing[:2])
            if row:
                rows.append({"case": case, "series": series, "group": group, "method": name} | row)
    return rows


def show(rows: list[dict]) -> None:
    keys = dict.fromkeys((r["series"], r["group"], r["method"]) for r in rows)
    print(f"{'series':6s} {'group':10s} {'method':24s}  n   mean  median   p95  outward  dice")
    for s, g, m in sorted(keys, key=lambda k: k[:2]):
        q = [r for r in rows if (r["series"], r["group"], r["method"]) == (s, g, m)]
        cases = {r["case"] for r in q}
        q = [
            {c: np.mean([r[c] for r in q if r["case"] == n]) for c in ("mean", "median", "p95", "outward", "dice")}
            for n in cases
        ]
        v = [np.mean([r[c] for r in q]) for c in ("mean", "median", "p95", "outward", "dice")]
        print(f"{s:6s} {g:10s} {m:24s} {len(q):2d}" + "".join(f"{x:7.3f}" for x in v))


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("--cases", nargs="+", required=True)
    p.add_argument("--series", nargs="+", default=["sag", "t2", "t1", "cor", "ax"])
    p.add_argument("--methods", nargs="+", default=["nearest", "smooth", "soft"])
    p.add_argument("--out", type=Path)
    p.add_argument("--workers", type=int, default=5)
    p.add_argument("--degraded", type=float, help="start from the truth instead; wobble in mm")
    a = p.parse_args()
    tasks = [(a.root, c, s, a.methods) for c in a.cases for s in a.series]
    if a.degraded is not None:
        tasks = [(*t, a.degraded) for t in tasks]
    with Pool(a.workers) as pool:
        work = pool.imap(job if a.degraded is None else degraded_job, tasks)
        rows = [r for part in work for r in part]
    if a.out:
        a.out.write_text("".join(json.dumps(r) + "\n" for r in rows))
    show(rows)


if __name__ == "__main__":
    main()
