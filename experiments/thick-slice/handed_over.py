"""TotalSegmentator on thick slices: the images as they are against images filled in along the slice axis.

    python handed_over.py myo <sets of stepped.py> <out.jsonl> --cases 01 03 ...
    python handed_over.py spider <folder of series.py> <out.jsonl> --cases 5 7 ...

Labels are those of ``stepped.py segment`` (``base``: as they are, ``cubic``: filled in, as a run does
since 2026-12-27; ``iso``: taken to the model's grid on all three axes). Everything is judged on the
slices of the scan, outline against outline within the slice, both ways, in mm.

``myo``: muscles outlined by hand. ``spider``: every structure that the same model finds in the thin scan
the thick series was made from (``thin-model``; no truth, but not a thick series either), and vertebrae
and discs against the masks of the data set.
"""

from __future__ import annotations

import argparse
import json
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from outlines import truth_of
from scipy import ndimage

from trasluz.core.structures import StructureTable
from trasluz.core.volume import Volume, load_nifti

HAND = {"autochthon_left": 1, "autochthon_right": 2, "iliopsoas_left": 3, "iliopsoas_right": 4}
MUSCLES = ("autochthon", "iliopsoas", "gluteus", "quadriceps", "thigh", "sartorius")
VESSELS = ("aorta", "inferior_vena", "portal", "iliac_artery", "iliac_vena", "pulmonary_vein", "superior_vena",
           "brachiocephalic", "subclavian", "carotid")
SPINE = ("vertebrae", "intervertebral_discs", "sacrum", "spinal_cord")
BONES = ("hip_", "femur", "humerus", "scapula", "clavicula", "tibia", "fibula", "rib", "sternum")
MIN_ML = 1.0


def group(key: str) -> str:
    if key.startswith("hand:") or key.startswith(MUSCLES):
        return "muscles"
    if key.startswith("mask:") or key in SPINE:
        return "spine, before the spine model"
    return "vessels" if key.startswith(VESSELS) else "other bones" if key.startswith(BONES) else "organs"


def edge(mask: np.ndarray) -> np.ndarray:
    return mask & ~ndimage.binary_erosion(mask, np.ones((3, 3)), border_value=1)


class Reference:
    """Masks on another grid, seen at the voxel centres of the thick series."""

    def __init__(self, volume: Volume, image: Volume) -> None:
        self.volume, self.image = volume, image
        self.back = np.linalg.inv(volume.affine) @ image.affine
        self.boxes = ndimage.find_objects(volume.data.astype(np.int32))

    def __call__(self, values: list[int]) -> np.ndarray:
        """1 inside, 0 outside, linear between the centres."""
        out = np.zeros(self.image.shape, np.float32)
        boxes = [self.boxes[v - 1] for v in values if v <= len(self.boxes) and self.boxes[v - 1] is not None]
        if not boxes:
            return out
        low = np.array([max(min(b[a].start for b in boxes) - 2, 0) for a in range(3)])
        high = np.array([max(b[a].stop for b in boxes) + 2 for a in range(3)])
        part = np.isin(self.volume.data[tuple(map(slice, low, high))], values).astype(np.float32)
        corners = np.stack(np.meshgrid(*zip(low, high), indexing="ij"), -1).reshape(-1, 3)
        there = np.linalg.inv(self.back)
        at = corners @ there[:3, :3].T + there[:3, 3]
        a = np.clip(np.floor(at.min(0)), 0, out.shape).astype(int)
        b = np.clip(np.ceil(at.max(0)) + 1, 0, out.shape).astype(int)
        if np.all(b > a):
            out[tuple(map(slice, a, b))] = ndimage.affine_transform(
                part, self.back[:3, :3], self.back[:3, :3] @ a + self.back[:3, 3] - low, tuple(b - a), order=1)
        return out


def compare(mine: np.ndarray, goal: np.ndarray, pitch, valid: np.ndarray | None) -> dict | None:
    """Slices last. Only slices where both hold the structure; the others are counted."""
    distances, both, sizes, missed, extra = [], 0, 0, 0, 0
    for k in range(goal.shape[2]):
        a, b = mine[..., k], goal[..., k]
        ok = np.ones(a.shape, bool) if valid is None else valid[..., k]
        a_any, b_any = (a & ok).any(), (b & ok).any()
        missed, extra = missed + (b_any and not a_any), extra + (a_any and not b_any)
        both, sizes = both + 2 * np.count_nonzero(a & b & ok), sizes + np.count_nonzero(a & ok) + np.count_nonzero(b & ok)
        ea, eb = edge(a) & ok, edge(b) & ok
        if not (ea.any() and eb.any()):
            continue
        distances += [ndimage.distance_transform_edt(~eb, sampling=pitch)[ea],
                      ndimage.distance_transform_edt(~ea, sampling=pitch)[eb]]
    if not distances:
        return None
    d = np.concatenate(distances)
    return {"error": float(d.mean()), "p95": float(np.percentile(d, 95)), "dice": both / sizes,
            "missed": int(missed), "extra": int(extra)}


def labels_of(folder: Path, image: Volume):
    """The labels on the slices of the scan, and the number of each structure."""
    labels = load_nifti(folder / "labels.nii.gz")
    if labels.shape != image.shape:  # linear on each axis is nearest here only where the grids agree
        q = np.linalg.inv(labels.affine) @ image.affine
        data = np.asarray(labels.data)
        best, out = np.full(image.shape, 0.5, np.float32), np.zeros(image.shape, np.uint8)
        for v in np.unique(data)[1:]:
            seen = ndimage.affine_transform((data == v).astype(np.float32), q[:3, :3], q[:3, 3], image.shape, order=1, mode="nearest")
            better = seen >= best
            out[better], best[better] = v, seen[better]
        labels = image.with_data(out)
    return labels.data, {s.key: s.label for s in StructureTable.load(folder / "structures.json").structures}


def goals_of(kind: str, root: Path, case: str) -> tuple[Path, Volume, dict]:
    """The folder with the labels, the thick images, and per name: the structure to look at, the mask to
    compare it with, and where it may be judged."""
    here = root / case
    folder = here if kind == "myo" else here / "sag"
    image = load_nifti(folder / "image.nii.gz")
    goals: dict[str, tuple[str, np.ndarray, np.ndarray | None]] = {}
    if kind == "myo":
        truth = load_nifti(here / "truth.nii.gz")
        see = Reference(truth, image)
        height = np.stack(np.meshgrid(*map(np.arange, image.shape), indexing="ij"), -1) @ image.affine[2, :3] + image.affine[2, 3]
        for key, value in HAND.items():
            z = truth.index_to_patient(np.argwhere(truth.data == value))[:, 2]
            goals["hand:" + key] = key, see([value]) >= 0.5, (height > z.min() + 6) & (height < z.max() - 6)
    else:
        thin = load_nifti(here / "thin-model/labels.nii.gz")
        see = Reference(thin, image)
        for s in StructureTable.load(here / "thin-model/structures.json").structures:
            if np.count_nonzero(thin.data == s.label) * thin.voxel_volume_mm3 > 1000 * MIN_ML:
                goals[s.key] = s.key, see([s.label]) >= 0.5, None
        masks = truth_of(root, case, "sag")
        see, present = Reference(masks, image), np.unique(masks.data)
        goals["mask:vertebrae"] = "vertebrae", see([int(v) for v in present if 0 < v < 100]) >= 0.5, None
        goals["mask:discs"] = "intervertebral_discs", see([int(v) for v in present if v > 200]) >= 0.5, None
    return folder, image, goals


def rows_of(job) -> list[dict]:
    kind, root, case, ways = job
    folder, image, goals = goals_of(kind, root, case)
    axis = int(np.argmax(image.spacing))
    pitch = [s for a, s in enumerate(image.spacing) if a != axis]
    rows = []
    for way in ways:
        labels, numbers = labels_of(folder / way, image)
        for name, (key, goal, valid) in goals.items():
            mine = labels == numbers.get(key, 255)
            if name.startswith("mask:"):  # the masks end where the scan of the set does: same slices only
                mine = mine & ndimage.binary_dilation(goal, iterations=12)
            got = compare(*(np.moveaxis(v, axis, 2) for v in (mine, goal)), pitch,
                          None if valid is None else np.moveaxis(valid, axis, 2))
            rows.append({"case": case, "key": name, "group": group(name), "way": way, **(got or {})})
    return rows


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("kind", choices=("myo", "spider"))
    p.add_argument("root", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--cases", nargs="+", required=True)
    p.add_argument("--ways", nargs="+", default=["base", "cubic"])
    p.add_argument("--workers", type=int, default=3)
    a = p.parse_args()
    with Pool(a.workers) as pool:
        rows = [r for part in pool.imap(rows_of, [(a.kind, a.root, c, a.ways) for c in a.cases]) for r in part]
    a.out.write_text("".join(json.dumps(r) + "\n" for r in rows))
    at = {(r["case"], r["key"], r["way"]): r for r in rows if "error" in r}
    lost = {w: sum("error" not in r for r in rows if r["way"] == w) for w in a.ways}
    print("structures without any outline in common:", lost)

    def line(title: str, keys: set) -> None:
        for way in a.ways[1:]:
            pairs = [(at[c, k, a.ways[0]], at[c, k, way]) for c, k in sorted(keys)
                     if (c, k, a.ways[0]) in at and (c, k, way) in at]
            if not pairs:
                continue
            mean = {q: [np.mean([x[i][q] for x in pairs]) for i in (0, 1)] for q in ("error", "p95", "dice", "missed", "extra")}
            better = sum(y["error"] < x["error"] - 0.01 for x, y in pairs)
            worse = sum(y["error"] > x["error"] + 0.01 for x, y in pairs)
            print(f"{title:32s} {way:6s} {len(pairs):3d}  error {mean['error'][0]:.2f} -> {mean['error'][1]:.2f}  p95 {mean['p95'][0]:.1f} -> {mean['p95'][1]:.1f}"
                  f"  dice {mean['dice'][0]:.3f} -> {mean['dice'][1]:.3f}  better {better} worse {worse}"
                  f"  slices missed {mean['missed'][0]:.1f} -> {mean['missed'][1]:.1f}, extra {mean['extra'][0]:.1f} -> {mean['extra'][1]:.1f}")

    every = {(r["case"], r["key"]) for r in rows}
    for name in dict.fromkeys(group(k) for _, k in sorted(every, key=lambda e: group(e[1]))):
        line(name.upper(), {e for e in every if group(e[1]) == name and not e[1].startswith("mask:")})
        kinds = {k: k.removesuffix("_left").removesuffix("_right") for _, k in every if group(k) == name}
        for kind in sorted(set(kinds.values())):
            line("  " + kind, {e for e in every if kinds.get(e[1]) == kind})


if __name__ == "__main__":
    main()
