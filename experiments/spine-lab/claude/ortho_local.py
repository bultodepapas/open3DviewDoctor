"""Private runs of Claude Ortho on registered stacks. Keep every output in the lab.

The inputs are a registration table with one rigid matrix and slice thickness
per stack, and a folder of NIfTI volumes. Nothing here writes to the checkout.
"""

import argparse
import json
import os
import time
from pathlib import Path

import nibabel as nib
import numpy as np
import ortho_core as oc
import ortho_cross as ox
from scipy.ndimage import gaussian_filter

T2 = ("source", "cross", "ax3", "ax4", "ax5")


def load(table, volumes, keys=T2):
    """Stacks in the registered frame, planes last, intensities untouched."""
    info = json.loads(Path(table).read_text())["stacks"]
    out = {}
    for key in keys:
        entry = info[key]
        if not entry["accepted"]:
            raise ValueError("Unregistered stack")
        image = nib.load(Path(volumes) / f"{key}.nii.gz")
        data = np.asarray(image.dataobj, dtype="f")
        # The table uses the patient frame with x to the left and y to the back.
        affine = (
            np.linalg.inv(np.array(entry["matrix"]))
            @ np.diag([-1.0, -1.0, 1.0, 1.0])
            @ image.affine
        )
        out[key] = oc.Stack(key, data, affine, float(entry["thickness"]), entry["seq"])
    return out


def crop_bounds(stack, crop_affine, crop_shape):
    """In-plane index bounds of an earlier crop of the reference stack."""
    low = np.linalg.solve(stack.affine, np.asarray(crop_affine)[:, 3])[:3]
    low = np.rint(low).astype(int)
    if abs(low[2]) > 0:
        raise ValueError("Crop is not aligned with the reference planes")
    return low[:2], low[:2] + np.array(crop_shape[:2])


def hide(stack, planes):
    data = stack.data.copy()
    data[:, :, list(planes)] = np.nan
    return oc.Stack(stack.name, data, stack.affine, stack.thickness, stack.contrast)


def scores(estimate, target, spacing, valid=None):
    """Mean absolute error, the same on strong in-plane gradients, and its 95th centile."""
    smooth = gaussian_filter(target, (1.0, 1.0, 0.0))
    gradient = np.hypot(*np.gradient(smooth, *spacing[:2], axis=(0, 1)))
    if valid is None:
        valid = np.ones(target.shape, bool)
    level = np.array(
        [np.quantile(gradient[:, :, k][valid[:, :, k]], 0.90) for k in range(target.shape[2])]
    )
    edge = (gradient >= level) & valid
    error = np.abs(estimate - target)
    return [
        float(error[valid].mean()),
        float(error[edge].mean()),
        float(np.quantile(error[valid], 0.95)),
    ]


def prepare(
    stacks,
    reference,
    hidden,
    window,
    steps,
    margin=4,
    keep=None,
    thickness=None,
    sigma=None,
    motion=False,
):
    """De-interpolate, scale to the retained reference contrast and build blocks.

    `hidden` maps a stack name to planes withheld from every estimate, including
    the contrast scale and the noise level.
    """
    low, high = window
    ref = stacks[reference]
    masked = {k: hide(s, hidden.get(k, ())) for k, s in stacks.items() if keep is None or k in keep}
    retained = masked[reference].data[low[0] : high[0], low[1] : high[1]]
    retained = retained[:, :, np.isfinite(retained).all(axis=(0, 1))]
    lo, hi = np.percentile(retained, [0.25, 99.8])
    unit = float(hi - lo)
    small = {}
    for k, s in masked.items():
        d = oc.deinterpolate(s, oc.acquired_matrix(stacks[k].data))
        small[k] = oc.Stack(k, d.data / unit, d.affine, d.thickness, d.contrast)
    sref = small[reference]
    if motion:
        from dataclasses import replace

        small = {
            k: s if k == reference else replace(s, shifts=ox.plane_motion(sref, s))
            for k, s in small.items()
        }
    ratio = np.array(sref.data.shape[:2]) / np.array(ref.data.shape[:2])
    top = np.array(sref.data.shape[:2]) - 1
    g_low = np.maximum(0, np.floor(low * ratio).astype(int) - margin)
    g_high = np.minimum(top, np.ceil((high - 1) * ratio).astype(int) + margin)
    grid = oc.grid_on(sref, g_low, g_high, steps)
    blocks = [oc.observe(small[reference], grid, degree=0, thickness=thickness)]
    blocks += [oc.observe(s, grid, thickness=thickness) for k, s in small.items() if k != reference]
    levels, parallel = {}, []
    for b in blocks[1:]:
        if sigma in ("bars", "bars+gain"):
            other = small[b.name]
            if not ox.crosses(sref, other):
                parallel.append(b)
                continue
            pairs = ox.bars(sref, other, step=1.0)
            world = b.index @ other.affine[:3, :3].T + other.affine[:3, 3]
            if sigma == "bars":
                slope = ox.agreement(pairs)["slope"]
                local = ox.disagreement(pairs, slope)(world) * slope
            else:
                b.coefficient, at_bars = ox.shading(pairs, other)
                b.gain = np.clip(b.basis @ b.coefficient, 0.2, 5).astype("f")
                b.frozen = True
                local = ox.disagreement(pairs, at_bars)(world) * b.gain
            levels[b.name] = float(np.median(local))
            b.sigma = np.sqrt(b.sigma**2 + local**2).astype("f")
        elif sigma is not None:
            b.sigma = float(sigma)
    # A stack parallel to the reference shares no bars with it. It borrows the
    # typical bar error of its own exam, named before the slash, and keeps a
    # fitted gain.
    for b in parallel:
        exam = b.name.split("/")[0]
        same = [v for k, v in levels.items() if k.split("/")[0] == exam] or list(levels.values())
        if same:
            b.sigma = float(np.hypot(b.sigma, np.median(same)))
    return small, grid, blocks, (float(lo), unit)


def gain_at(block, index, shape):
    if block is None or block.coefficient is None:
        return np.ones(len(index))
    return np.clip(oc.polynomial(index, shape, 2) @ block.coefficient, 0.2, 5)


def predict_plane(small, native_shape, grid, x, block, plane, thickness=None):
    """A withheld plane on the displayed matrix, and where the lattice covers it.

    Predict on the sampled matrix. Outside the lattice use the mean of the two
    neighbouring planes, so that the zero-filling step sees a complete plane.
    """
    n0, n1 = small.data.shape[:2]
    index = oc.voxels(small, [plane]).astype(float)
    a, ok = oc.rows(small, grid, index, thickness)
    value = gain_at(block, index, small.data.shape) * (a @ x.ravel())
    fill = 0.5 * (small.data[:, :, plane - 1] + small.data[:, :, plane + 1])
    low = np.where(ok.reshape(n0, n1), value.reshape(n0, n1), fill)
    shown = oc.reinterpolate(low, native_shape[:2])
    cover = oc.reinterpolate(ok.reshape(n0, n1).astype(float), native_shape[:2]) > 0.999
    return shown, cover


def evaluate(stacks, small, grid, blocks, x, reference, hidden, window, unit, thickness=None):
    by_name = {b.name: b for b in blocks}
    out = {}
    for key, planes in hidden.items():
        native = stacks[key]
        planes = list(planes)
        full = [
            predict_plane(small[key], native.data.shape, grid, x, by_name.get(key), p, thickness)
            for p in planes
        ]
        estimate = np.stack([f[0] for f in full], axis=2)
        cover = np.stack([f[1] for f in full], axis=2).all(axis=2)
        if key == reference:
            box = (slice(window[0][0], window[1][0]), slice(window[0][1], window[1][1]))
        else:
            r, c = np.flatnonzero(cover.any(axis=1)), np.flatnonzero(cover.any(axis=0))
            inner = cover[r.min() : r.max() + 1, c.min() : c.max() + 1]
            # Largest centred rectangle that the lattice covers completely.
            r = r[inner.mean(axis=1) > 0.5]
            c = c[cover[r.min() : r.max() + 1][:, c].mean(axis=0) > 0.999]
            box = (slice(r.min(), r.max() + 1), slice(c.min(), c.max() + 1))
            if not cover[box].all():
                rr = np.flatnonzero(cover[box].all(axis=1))
                box = (slice(box[0].start + rr.min(), box[0].start + rr.max() + 1), box[1])
        target = native.data[box][:, :, planes] / unit
        linear = (
            0.5
            * (
                native.data[box][:, :, [p - 1 for p in planes]]
                + native.data[box][:, :, [p + 1 for p in planes]]
            )
            / unit
        )
        out[key] = {
            "model": scores(estimate[box], target, native.spacing),
            "linear": scores(linear, target, native.spacing),
            "pixels": int(target.size),
        }
    return out


def holdout(
    stacks,
    reference,
    hidden,
    window,
    steps,
    options,
    keep=None,
    thickness=None,
    log=print,
    sigma=None,
    motion=False,
):
    """Predict withheld planes from the remaining planes of the listed stacks."""
    t0 = time.time()
    small, grid, blocks, (_lo, unit) = prepare(
        stacks,
        reference,
        hidden,
        window,
        steps,
        keep=keep,
        thickness=thickness,
        sigma=sigma,
        motion=motion,
    )
    fit = oc.reconstruct(blocks, grid, start=oc.linear_start(small[reference], grid), **options)
    out = evaluate(stacks, small, grid, blocks, fit.x, reference, hidden, window, unit, thickness)
    log(
        f"  {time.time() - t0:6.1f}s grid {grid.shape} its {fit.iterations} "
        f"gains {[round(float(b.gain.mean()), 3) for b in blocks]} "
        f"sigma {[round(float(np.mean(b.sigma)), 4) for b in blocks]}"
    )
    return out, fit, grid, blocks


def main():
    p = argparse.ArgumentParser()
    p.add_argument("table")
    p.add_argument("volumes")
    p.add_argument("crop", help="JSON with crop_affine and crop_shape of the reference stack")
    p.add_argument("out")
    p.add_argument("--steps", type=int, default=5)
    p.add_argument("--plan", default="first")
    args = p.parse_args()
    os.umask(0o077)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    stacks = load(args.table, args.volumes)
    crop = json.loads(Path(args.crop).read_text())
    window = crop_bounds(stacks["source"], crop["crop_affine"], crop["crop_shape"])
    planes = list(range(1, stacks["source"].data.shape[2] - 1, 3))
    import ortho_plans

    results = ortho_plans.run(args.plan, stacks, window, planes, args.steps, out)
    (out / f"{args.plan}.json").write_text(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
