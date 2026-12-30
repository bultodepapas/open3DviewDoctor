"""Private build of the Claude Ortho volume with its uncertainty. Lab outputs only.

Writes the fused estimate, a per-voxel standard deviation from posterior draws,
a map of which stacks look at each voxel, and a record of how the deviation
behaved on withheld planes. Nothing here is clinically validated.
"""

import argparse
import json
import os
import time
from multiprocessing import Pool
from pathlib import Path

import nibabel as nib
import numpy as np
import ortho_core as oc
import ortho_local as ol
from ortho_plans import FROZEN
from scipy.ndimage import gaussian_filter, uniform_filter1d
from scipy.stats import spearmanr

_STATE = {}


def _draw(seed):
    s = _STATE
    return oc.sample(s["blocks"], s["grid"], s["fit"], np.random.default_rng(seed), **s["options"])


def draw_spread(blocks, grid, fit, count, workers, thickness, seed=0, smooth=1.5, lead=None):
    """Deviation of a reference slice centred on each node, from posterior draws.

    A draw perturbs every datum and every prior factor. The scanner measures an
    average across the slice, so each draw is averaged over the same width before
    its spread is taken. Only that quantity can be checked against a withheld
    plane. A few draws give a noisy variance. Average it over in-plane neighbours.

    The slice lies across lattice axis 2 unless `lead` names another axis for a node.
    """
    _STATE.update(
        blocks=blocks, grid=grid, fit=fit, options={"inner": 200, "tol": 1e-5, "ridge": 1e-3}
    )
    with Pool(workers) as pool:
        sampled = pool.map(_draw, [seed + 1 + i for i in range(count)])
    out = None
    for axis in (2, 0, 1):
        here = None if lead is None else lead == axis
        if axis != 2 and (here is None or not here.any()):
            continue
        width = max(1, round(thickness / grid.spacing[axis]))
        slabs = [
            uniform_filter1d(d - fit.x, width, axis=axis, mode="nearest") ** 2 for d in sampled
        ]
        blur = [0.0 if i == axis else smooth for i in range(3)]
        found = np.sqrt(gaussian_filter(np.mean(slabs, axis=0), blur))
        out = found if out is None else np.where(here, found, out)
    return out


def withheld(stacks, window, planes, steps, count, workers, seed=100):
    """Errors on withheld reference planes beside the two terms meant to explain them.

    `spread` is the deviation of the posterior draws. `travel` is the through-plane
    slope of the estimate times the distance to the nearest retained plane. It is
    the first-order error of carrying a value across the gap.
    """
    small, grid, blocks, (_, unit) = ol.prepare(
        stacks, "source", {"source": planes}, window, steps, sigma="bars+gain"
    )
    fit = oc.reconstruct(blocks, grid, start=oc.linear_start(small["source"], grid), **FROZEN)
    spread = draw_spread(blocks, grid, fit, count, workers, small["source"].thickness, seed=seed)
    full, _, _, (_, whole) = ol.prepare(stacks, "source", {}, window, steps, keep=("source",))
    index = oc.voxels(small["source"], planes).astype(float)
    a, ok = oc.rows(small["source"], grid, index)
    a, index = a[ok], index[ok].astype(int)
    target = full["source"].data[tuple(index.T)] * whole / unit
    # A plane centre falls on a lattice node, so the slab deviation is read there.
    to_grid = np.linalg.inv(grid.affine) @ small["source"].affine
    node = np.rint(index @ to_grid[:3, :3].T + to_grid[:3, 3]).astype(int)
    mean = a @ fit.x.ravel()
    slope = np.abs(np.gradient(fit.x, grid.spacing[2], axis=2))
    return {
        "error": target - mean,
        "spread": spread[tuple(node.T)],
        "travel": (a @ slope.ravel()) * small["source"].spacing[2],
        "noise": float(blocks[0].sigma),
    }


def deviation(model, spread, travel):
    return np.sqrt(model["spread"] * spread**2 + model["travel"] * travel**2)


def spread_model(run, most=300000):
    """Weights of the two terms by Gaussian likelihood, then one factor for 90% coverage.

    Least squares on squared errors lets a few large errors set the floor for
    every pixel. The likelihood weighs each pixel by its own stated variance.
    """
    from scipy.optimize import minimize

    pick = slice(None, None, max(1, len(run["error"]) // most))
    error, spread, travel = (run[k][pick].astype(float) ** 2 for k in ("error", "spread", "travel"))

    def loss(log_weights):
        variance = (
            run["noise"] ** 2 + np.exp(log_weights[0]) * spread + np.exp(log_weights[1]) * travel
        )
        return np.mean(np.log(variance) + error / variance)

    best = minimize(loss, [0.0, np.log(0.1)], method="Nelder-Mead")
    model = {"spread": float(np.exp(best.x[0])), "travel": float(np.exp(best.x[1])), "factor": 1.0}
    z = run["error"] / np.sqrt(
        deviation(model, run["spread"], run["travel"]) ** 2 + run["noise"] ** 2
    )
    model["factor"] = float(np.quantile(np.abs(z), 0.9) / 1.6449)
    return model


def check(model, run):
    """How a stated deviation behaves on planes that did not set it."""
    stated = model["factor"] * np.sqrt(
        deviation(model, run["spread"], run["travel"]) ** 2 + run["noise"] ** 2
    )
    error = np.abs(run["error"])
    plain = np.sqrt(run["spread"] ** 2 + run["noise"] ** 2)
    order = np.array_split(np.argsort(stated), 5)
    return {
        "mean_abs_error": float(error.mean()),
        "coverage_90": float(np.mean(error <= 1.6449 * stated)),
        "coverage_90_draws_only": float(np.mean(error <= 1.6449 * plain)),
        "rank_correlation": float(spearmanr(stated[::7], error[::7]).statistic),
        "rank_correlation_draws_only": float(spearmanr(plain[::7], error[::7]).statistic),
        # Does a larger stated deviation go with a larger error?
        "stated_and_error_by_quintile": [
            [float(stated[i].mean()), float(error[i].mean())] for i in order
        ],
    }


def level_check(model, runs, bins=40):
    """Would a monotone map of the stated deviation fix its level? Fitted on the first run.

    The map is not used for the delivered volume. Its gaps are half as wide as
    the withheld ones, so most of its deviations fall below the mapped range.
    """

    def raw(run):
        return deviation(model, run["spread"], run["travel"])

    first = runs[0]
    parts = np.array_split(np.argsort(raw(first)), bins)
    x = np.array([raw(first)[i].mean() for i in parts])
    y = np.array(
        [np.sqrt(max(np.mean(first["error"][i] ** 2) - first["noise"] ** 2, 0)) for i in parts]
    )
    y = np.maximum.accumulate(y)
    out = []
    for run in runs:
        stated = np.sqrt(np.interp(raw(run), x, y) ** 2 + run["noise"] ** 2)
        order = np.array_split(np.argsort(stated), 5)
        out.append(
            [
                [float(stated[i].mean()), float(np.sqrt(np.mean(run["error"][i] ** 2)))]
                for i in order
            ]
        )
    return out


def calibrate(stacks, window, steps, count, workers, cache=None, log=print):
    """Set the deviation model on one set of withheld planes and check it on two others."""
    last = stacks["source"].data.shape[2] - 1
    sets = [list(range(first, last, 3)) for first in (1, 2, 3)]
    if cache is not None and cache.exists():
        saved = np.load(cache)
        runs = [
            {k: saved[f"{k}{i}"] for k in ("error", "spread", "travel")}
            | {"noise": float(saved[f"noise{i}"])}
            for i in range(len(sets))
        ]
    else:
        runs = [
            withheld(stacks, window, planes, steps, count, workers, seed=100 * (i + 1))
            for i, planes in enumerate(sets)
        ]
        if cache is not None:
            np.savez_compressed(
                cache,
                **{
                    f"{k}{i}": np.asarray(v, "f")
                    for i, run in enumerate(runs)
                    for k, v in run.items()
                },
            )
    model = spread_model(runs[0])
    record = {
        "draws": count,
        "model": model,
        "fitted_on": sets[0],
        "sets": [{"planes": planes, **check(model, run)} for planes, run in zip(sets, runs)],
        "stated_and_rms_error_by_quintile_after_monotone_map": level_check(model, runs),
    }
    log("calibration", json.dumps(record), flush=True)
    return record


def main():
    p = argparse.ArgumentParser()
    p.add_argument("table")
    p.add_argument("volumes")
    p.add_argument("crop")
    p.add_argument("out")
    p.add_argument("--steps", type=int, default=6)
    p.add_argument("--draws", type=int, default=16)
    p.add_argument("--workers", type=int, default=6)
    args = p.parse_args()
    os.umask(0o077)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    stacks = ol.load(args.table, args.volumes)
    crop = json.loads(Path(args.crop).read_text())
    window = ol.crop_bounds(stacks["source"], crop["crop_affine"], crop["crop_shape"])
    t0 = time.time()
    record = {
        "recipe": {k: (list(v) if isinstance(v, tuple) else v) for k, v in FROZEN.items()},
        "steps": args.steps,
        "clinical_validation": False,
    }
    record["calibration"] = calibrate(
        stacks, window, 5, args.draws, args.workers, cache=out / "withheld.npz"
    )
    model = record["calibration"]["model"]

    small, grid, blocks, (_lo, unit) = ol.prepare(
        stacks, "source", {}, window, args.steps, sigma="bars+gain"
    )
    start = oc.linear_start(small["source"], grid)
    fit = oc.reconstruct(blocks, grid, start=start, **FROZEN)
    print("fit", round(time.time() - t0), "s", grid.shape, flush=True)
    spread = draw_spread(blocks, grid, fit, args.draws, args.workers, small["source"].thickness)
    # Distance of every lattice plane to the nearest measured reference plane, in mm.
    to_stack = np.linalg.inv(small["source"].affine) @ grid.affine
    depth = to_stack[2, 2] * np.arange(grid.shape[2]) + to_stack[2, 3]
    nearest = np.clip(np.rint(depth), 0, small["source"].data.shape[2] - 1)
    reach = np.abs(depth - nearest) * small["source"].spacing[2]
    slope = np.abs(np.gradient(fit.x, grid.spacing[2], axis=2))
    stated = model["factor"] * deviation(model, spread, slope * reach)
    seen = np.zeros(grid.shape, np.uint8)
    for bit, b in enumerate(blocks):
        flag = 1 if bit == 0 else (2 if b.name == "cross" else 4)
        seen |= (
            (flag * ((b.at @ np.ones(b.a.shape[0], "f")) > 1e-3))
            .astype(np.uint8)
            .reshape(grid.shape)
        )
    # NIfTI wants x to the right and y to the front. The lattice frame has x left, y back.
    ras = np.diag([-1.0, -1.0, 1.0, 1.0]) @ grid.affine
    for name, data in (
        ("claude-ortho", fit.x * unit),
        ("claude-ortho-sd", stated * unit),
        ("linear", start * unit),
        ("support", seen),
    ):
        nib.save(
            nib.Nifti1Image(np.asarray(data, dtype=data.dtype if name == "support" else "f"), ras),
            out / f"{name}.nii.gz",
        )
    np.save(out / "volume.npy", fit.x.astype("f"))
    np.save(out / "sd.npy", stated.astype("f"))
    np.save(out / "linear.npy", start.astype("f"))
    np.save(out / "support.npy", seen)
    np.save(out / "spread.npy", spread.astype("f"))
    np.save(out / "affine.npy", grid.affine)
    record.update(
        shape=list(grid.shape),
        spacing_mm=grid.spacing.tolist(),
        unit=unit,
        stacks={
            b.name: {
                "rows": len(b.y),
                "gain_mean": float(b.gain.mean()),
                "sigma_mean": float(np.mean(b.sigma)),
            }
            for b in blocks
        },
        sd_mean=float(stated.mean()),
        seconds=round(time.time() - t0),
    )
    (out / "build.json").write_text(json.dumps(record, indent=1) + "\n")
    print(json.dumps(record["stacks"]), flush=True)


if __name__ == "__main__":
    main()
