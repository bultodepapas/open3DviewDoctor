"""Inspect paired synthetic errors with all models and unfavorable comparisons intact."""

import json
from pathlib import Path

import numpy as np
import ten_ablation
import ten_models
import ten_scenes
import ten_transfer
import ten_trial
from paired_stats import summarize
from simultaneous import simultaneous

HERE = Path(__file__).resolve().parent
FOLDER = HERE / "ten-results"
NAMES = {
    "linear": "Linear",
    "fusion": "Fusion 16",
    "tgv": "Generalized variation",
    "phase": "Phase field",
    "tensor": "Tensor diffusion",
    "rank": "Local low rank",
    "wavelet": "Starlet wavelets",
    "fractional": "Fractional Laplacian",
    "mixture": "Gaussian mixture",
    "nonlocal": "Nonlocal graph",
    "transport": "Mass transport",
    "flow": "Optical flow",
}
NOTES = {
    "linear": "Interpolate the nearest retained slices. No intersecting views enter this baseline.",
    "fusion": "Fit the native slab averages and eligible crossing rays with a noise-adaptive gradient penalty. This estimate starts all ten experiments.",
    "tgv": "Fit the intensity and an auxiliary slope field. Penalize changes in the slope to preserve ramps between borders.",
    "phase": "Estimate an edge field jointly with intensity. The field relaxes smoothing where a discontinuity is plausible.",
    "tensor": "Smooth preferentially along the boundary. Local gradients define which direction to protect.",
    "rank": "Factor small blocks into singular vectors. Shrink weak components and shift the blocks between iterations.",
    "wavelet": "Split the correction into two scales and a smooth residual. Shrink the smaller detail coefficients.",
    "fractional": "Filter the correction with a fractional power of the Laplacian on a reflecting grid.",
    "mixture": "Fit four intensity populations. Use local membership and conditional variance to damp uncertain adjustments.",
    "nonlocal": "Link similar neighborhoods, including ones up to four grid steps apart. Penalize disagreement over the weighted graph.",
    "transport": "Interpolate the mass of light and dark intensities along rows and columns using their cumulative distributions.",
    "flow": "Estimate the motion of brightness patterns on two spatial scales and warp the neighboring planes toward each other.",
}
CASES = {
    "smooth": "Smooth",
    "notch": "Narrow notch",
    "bands": "Fine layers",
    "noise": "High noise",
    "gain": "Contrast shift",
    "displaced": "Misaligned",
    "twist": "Twisting object",
    "shell": "Thin shell",
    "rician": "Magnitude noise",
    "parallel": "Parallel only",
    "thin_bright": "Thin · bright",
    "thin_dark": "Thin · dark",
    "thick_bright": "Thick · bright",
    "thick_dark": "Thick · dark",
}


def aggregate(index, seeds, cases, keys):
    metrics = {}
    old, new, pairs = [], [], []
    for k in keys:
        table = {
            name: np.array([[float(index[s, c, name][k]) for c in cases] for s in seeds])
            for name in NAMES
        }
        ref = table["fusion"]
        stats = {}
        for name in NAMES:
            if name == "fusion":
                continue
            a = table[name]
            stats[name] = summarize(ref, a)
            if name in ten_models.MODELS:
                old.append(ref.mean(1))
                new.append(a.mean(1))
                pairs.append((k, name))
        metrics[k] = {"cases": {m: x.mean(0).tolist() for m, x in table.items()}, "stats": stats}
    joint = simultaneous(np.column_stack(old), np.column_stack(new))
    for (key, name), p in zip(pairs, joint["p_max"], strict=True):
        metrics[key]["stats"][name]["p_max"] = p
    return {
        "metrics": metrics,
        "seeds": list(seeds),
        "cases": {c: CASES[c] for c in cases},
        "count": len(pairs),
    }


def payload(folder=FOLDER):
    i = ten_trial.verify(folder)
    j = ten_transfer.verify(folder)
    controls = {
        m: sum(
            int(i[s, c, m]["crossings"]) > 0 for c in ten_scenes.CONTROLS for s in ten_trial.TEST
        )
        for m in NAMES
    }
    return {
        "names": NAMES,
        "notes": NOTES,
        "controls": controls,
        "rays": ten_ablation.verify(folder),
        "standard": aggregate(i, ten_trial.TEST, ten_scenes.CASES, ten_trial.METRICS),
        "transfer": aggregate(j, ten_transfer.SEEDS, ten_transfer.CASES, ten_transfer.METRICS),
    }


def render(data):
    page = (HERE / "ten_report.html.in").read_text()
    return page.replace(
        "/*TRIAL*/",
        json.dumps(data, allow_nan=False, separators=(",", ":")).replace("<", r"\u003c"),
    )


if __name__ == "__main__":
    data = payload()
    (FOLDER / "summary.json").write_text(json.dumps(data, allow_nan=False, indent=2) + "\n")
    (FOLDER / "comparison.html").write_text(render(data))
