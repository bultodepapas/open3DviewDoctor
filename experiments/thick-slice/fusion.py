"""Upper bound of three-stack fusion: perfect outlines, known positions, thin mask as truth.

Sagittal, coronal and axial thick stacks are cut from the thin mask. Each is turned into an
interpolated signed-distance field on the thin grid, and the fields are combined.

    python fusion.py <spider folder> <out.jsonl> --workers 6
"""

from __future__ import annotations

import argparse
import json
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from candidates import signed
from common import DEV, HELD_OUT, boundary, crop, dice, load_mask, structure_class, surface_error

from trasluz.core.volume import Volume

SLICE_MM = 4.4  # simulated spacing, chosen for this experiment
CLAMP = 0.5  # slice intervals; the rule chosen by compare.py
SHIFTS_MM = (0.0, 1.0, 2.0)


def field(mask: np.ndarray, axis: int, spacing, clamp: float, smooth: bool):
    """Signed distance on the thin grid from every n-th slice along ``axis``, and mm to that slice."""
    step = max(round(SLICE_MM / spacing[axis]), 1)
    gap = step * spacing[axis]
    m = np.moveaxis(mask, axis, 2)
    pitch = [s for a, s in enumerate(spacing) if a != axis]
    ks = np.arange(step // 2, m.shape[2], step)
    d = np.stack([signed(m[:, :, k], pitch, clamp * gap) for k in ks], axis=2)
    at = np.clip((np.arange(m.shape[2]) - ks[0]) / step, 0, len(ks) - 1)
    low = np.minimum(np.floor(at).astype(int), len(ks) - 2)
    t = at - low
    if not smooth:
        t = np.round(t)
    out = d[:, :, low] * (1 - t) + d[:, :, low + 1] * t
    away = np.abs(at - np.round(at)) * gap
    return np.moveaxis(out, 2, axis), away.reshape([-1 if a == axis else 1 for a in range(3)])


def move(mask: np.ndarray, axis: int, mm: float, spacing) -> np.ndarray:
    return np.roll(mask, round(mm / spacing[axis]), axis=axis)


def job(task):
    root, case = task
    thin = crop(load_mask(root, case, "t2_SPACE"))
    rows = []
    normal = thin.direction[:, 2]
    # In-plane axes by patient direction: slices of the coronal stack are stacked along AP (y).
    ap = int(np.argmax(np.abs(thin.direction[1, :2])))
    si = 1 - ap
    for v in (int(v) for v in np.unique(thin.data) if v):
        where = np.argwhere(thin.data == v)
        pad = [int(np.ceil(2 * SLICE_MM / s)) for s in thin.spacing]
        lo = np.maximum(where.min(axis=0) - pad, 0)
        hi = where.max(axis=0) + np.array(pad) + 1
        affine = thin.affine.copy()
        affine[:3, 3] = thin.index_to_patient(lo)
        mask = thin.data[tuple(slice(a, b) for a, b in zip(lo, hi, strict=True))] == v
        grid = Volume(mask, affine)
        truth = boundary(grid, 1)
        sp = grid.spacing
        for shift in SHIFTS_MM:
            # The coronal stack is displaced along the body, the axial one front to back:
            # directions in which each of them is sharp, so the error is not hidden.
            seen = {"sag": (mask, 2), "cor": (move(mask, si, shift, sp), ap)}
            seen["ax"] = (move(mask, ap, shift, sp), si)
            f, near, w = {}, {}, {}
            for name, (m, axis) in seen.items():
                f[name], away = field(m, axis, sp, CLAMP, True)
                near[name] = field(m, axis, sp, CLAMP, False)[0] > 0
                w[name] = np.broadcast_to(1.0 / (away + 0.5), mask.shape)
            three = [f[n] > 0 for n in f]
            total = sum(w.values())
            results = {
                "sag nearest": near["sag"], "sag shape": three[0], "cor shape": three[1], "ax shape": three[2],
                "vote nearest": sum(near.values()) >= 2, "vote shape": sum(three) >= 2,
                "union": np.any(three, axis=0), "intersection": np.all(three, axis=0),
                "mean field": sum(f.values()) > 0,
                "weighted": sum(w[n] * f[n] for n in f) / total > 0,
                "weighted sag+cor": w["sag"] * f["sag"] + w["cor"] * f["cor"] > 0,
            }  # fmt: skip
            for name, got in results.items():
                if shift and name in ("sag nearest", "sag shape", "union", "intersection"):
                    continue
                row = {"case": case, "label": v, "class": structure_class(v), "shift_mm": shift}
                row |= {"method": name, "dice": dice(got, mask)}
                row["volume_pct"] = float(100 * (got.sum() / mask.sum() - 1))
                if got.any():
                    row |= surface_error(
                        boundary(grid.with_data(got), 1), truth, normal, 1.5 * max(sp)
                    )
                rows.append(row)
    return rows


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--workers", type=int, default=6)
    a = p.parse_args()
    with Pool(a.workers) as pool:
        rows = [r for part in pool.imap(job, [(a.root, c) for c in DEV + HELD_OUT]) for r in part]
    a.out.write_text("".join(json.dumps(r) + "\n" for r in rows))
    from tables import per_case

    for cls in ("vertebra", "disc", "canal"):
        print(f"\n{cls}\n{'method':18s} shift   mean    p95    max   dice   vol%")
        for m, s in dict.fromkeys((r["method"], r["shift_mm"]) for r in rows):
            q = [r for r in rows if (r["class"], r["method"], r["shift_mm"]) == (cls, m, s)]
            ok = [r for r in q if "mean" in r]
            v = [
                per_case(ok, lambda r, c=c: r[c]).mean()
                for c in ("mean", "p95", "max", "dice", "volume_pct")
            ]
            print(
                f"{m:18s} {s:5.1f}"
                + "".join(f"{x:7.3f}" for x in v)
                + ("" if len(ok) == len(q) else f"  lost {len(q) - len(ok)}")
            )


if __name__ == "__main__":
    main()
