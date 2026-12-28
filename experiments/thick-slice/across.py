"""Muscles drawn unevenly from slice to slice: do the neighbouring slices, or a second run, put them right?

    python across.py myo|spider <folder as for handed_over.py> <out.jsonl> --cases 5 7 ...

Every outline becomes a signed distance on its slice. ``smooth``: a straight line fitted over three slices
(weights 1, 2, 1), moving the outline by at most so many mm. ``+mirror``, ``+shift``: the mean with a run on
mirrored or shifted images (``stepped.py``). ``edges``: outlines moved to the edges of the image, as a run
does afterwards. ``uneven`` is the median of |d(k-1) - 2 d(k) + d(k+1)| on the outline, in mm: how much a
slice stands out from its neighbours.
"""

from __future__ import annotations

import argparse
import json
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from handed_over import compare, edge, goals_of
from scipy import ndimage

from trasluz.core.structures import StructureTable
from trasluz.core.volume import load_nifti
from trasluz.prepare import refine_labels

MOVES = (0.3, 0.5, 1.5)
FAR = 15.0


def distance(mask: np.ndarray, pitch) -> np.ndarray:
    out = np.full(mask.shape, -FAR, np.float32)
    for k in np.flatnonzero(mask.any((0, 1))):
        m = mask[..., k]
        d = ndimage.distance_transform_edt(m, sampling=pitch) - ndimage.distance_transform_edt(~m, sampling=pitch)
        out[..., k] = np.clip(d - np.where(m, 0.5, -0.5) * min(pitch), -FAR, FAR)
    return out


def smooth(d: np.ndarray, most: float) -> np.ndarray:
    out, held = d.copy(), np.flatnonzero((d > 0).any((0, 1)))
    for k in held:
        near = np.array([q for q in (k - 1, k, k + 1) if q in held])
        w = np.where(near == k, 2.0, 1.0)
        line = np.vander(near - k, min(2, len(near)), increasing=True)
        share = np.linalg.pinv(line * np.sqrt(w)[:, None])[0] * np.sqrt(w)
        out[..., k] += np.clip(np.tensordot(d[..., near], share, (2, 0)) - d[..., k], -most, most)
    return out


def uneven(d: np.ndarray, valid) -> float:
    found = []
    held = (d > 0).any((0, 1))
    for k in range(1, d.shape[2] - 1):
        if held[k - 1 : k + 2].all():
            on = edge(d[..., k] > 0) & (True if valid is None else valid[..., k])
            found.append(np.abs(d[..., k - 1] - 2 * d[..., k] + d[..., k + 1])[on])
    return float(np.median(np.concatenate(found))) if found and sum(map(len, found)) else float("nan")


def rows_of(job) -> list[dict]:
    kind, root, case = job
    folder, image, goals = goals_of(kind, root, case)
    axis = int(np.argmax(image.spacing))
    pitch = [s for a, s in enumerate(image.spacing) if a != axis]
    runs = {}
    for name in ("base", "cubic", "mirror", "shift"):
        if (folder / name / "labels.nii.gz").exists():
            labels = load_nifti(folder / name / "labels.nii.gz")
            numbers = {s.key: s.label for s in StructureTable.load(folder / name / "structures.json").structures}
            runs[name] = labels, numbers
    first, numbers = runs["base"]
    whole = image.with_data(image.data.astype(np.float32))
    runs["edges"] = refine_labels(whole, first.with_data(first.data.astype(np.uint8)), 1.5).labels, numbers
    fine, numbers = runs["cubic"]
    n = fine.shape[axis] // image.shape[axis]
    seen = image.with_data(np.take(fine.data, np.arange(n // 2, fine.shape[axis], n), axis).astype(np.uint8))
    runs["then edges"] = refine_labels(whole, seen, 1.5).labels, numbers
    swap = {"left": "right", "right": "left"}
    rows = []
    for name, (key, goal, valid) in goals.items():
        if not key.startswith(("autochthon", "iliopsoas")):
            continue

        def field(run: str, key=key) -> np.ndarray:
            labels, numbers = runs[run]
            if run == "mirror":
                key = "_".join(swap.get(part, part) for part in key.split("_"))
            mask = np.moveaxis(labels.data == numbers.get(key, 255), axis, 2)
            n = mask.shape[2] // image.shape[axis]
            mask = mask[..., n // 2 :: n]  # the slices of the scan
            d = distance(mask, pitch)
            if run == "mirror":
                return d[..., ::-1]
            back = [-0.75 / s for s in (*pitch, image.spacing[axis])]
            return ndimage.shift(d, back, order=1, mode="nearest") if run == "shift" else d

        d = {run: field(run) for run in runs}
        ways = {"as it is": d["base"], "edges": d["edges"], "filled in before": d["cubic"],
                "filled in, edges": d["then edges"]}
        ways |= {f"smooth {m} mm": smooth(d["base"], m) for m in MOVES}
        ways |= {f"filled in, smooth {m} mm": smooth(d["cubic"], m) for m in MOVES}
        ways |= {f"+{run}": (d["base"] + d[run]) / 2 for run in ("mirror", "shift") if run in d}
        goal, valid = np.moveaxis(goal, axis, 2), None if valid is None else np.moveaxis(valid, axis, 2)
        reference = uneven(distance(goal, pitch), valid)
        for way, field_ in ways.items():
            got = compare(field_ > 0, goal, pitch, valid)
            rows.append({"case": case, "key": name, "part": key.rsplit("_", 1)[0], "way": way, **(got or {}),
                         "uneven": uneven(field_, valid), "uneven_reference": reference})
    return rows


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("kind", choices=("myo", "spider"))
    p.add_argument("root", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--cases", nargs="+", required=True)
    p.add_argument("--workers", type=int, default=3)
    a = p.parse_args()
    with Pool(a.workers) as pool:
        rows = [r for part in pool.imap(rows_of, [(a.kind, a.root, c) for c in a.cases]) for r in part]
    a.out.write_text("".join(json.dumps(r) + "\n" for r in rows))
    for part in dict.fromkeys(r["part"] for r in rows):
        base = {(r["case"], r["key"]): r for r in rows if r["part"] == part and r["way"] == "as it is"}
        print(part, "uneven in the reference", round(float(np.nanmean([r["uneven_reference"] for r in base.values()])), 2))
        for way in dict.fromkeys(r["way"] for r in rows):
            q = [r for r in rows if r["part"] == part and r["way"] == way and "error" in r]
            better = sum(r["error"] < base[r["case"], r["key"]].get("error", np.inf) - 0.01 for r in q)
            print(f"  {way:26s} {len(q):3d}  error {np.mean([r['error'] for r in q]):.2f}  better {better}"
                  f"  uneven {np.nanmean([r['uneven'] for r in q]):.2f}")


if __name__ == "__main__":
    main()
