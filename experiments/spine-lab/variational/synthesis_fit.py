"""Calibrate bounded differential operators on synthetic development fields only."""

import json
import sys
from pathlib import Path

import numpy as np
import synthesis
import ten_blend
import ten_core
import ten_scenes
import ten_transfer
import ten_trial

FIT = (13001, 13002, 13003)
DEV = (13101, 13102, 13103, 13104)


def scene(seed, case):
    if case in ten_transfer.CASES:
        return ten_transfer.scene(seed, case)
    ref, others, truth, clean = ten_scenes.scene(seed, case)
    return ref, others, np.moveaxis(truth.data, 2, 0), clean[:, :, 4]


def problems(seed, case):
    ref, others, actual, target = scene(seed, case)
    full = ten_core.prepare(ref, others)
    masked = ten_core.prepare(ten_trial.erase(ref, 4), others, hidden=(4,))
    return full, masked, actual, target


def fit():
    inputs = []
    results = []
    weights = []
    for seed in FIT:
        for case in ten_blend.CASES:
            full, masked, actual, _ = problems(seed, case)
            for p in (full, masked):
                c = ten_blend.candidates(p)
                rng = np.random.default_rng([seed, len(inputs)])
                z = rng.choice(actual.size, 3500, replace=False)
                features = np.array([d.ravel()[z] for d in synthesis.basis(p, c)]).T
                inputs.append(features)
                results.append((actual - c["adaptive"]).ravel()[z])
                edge = np.linalg.norm(np.gradient(actual), axis=0).ravel()[z]
                weights.append(1.0 + 2 * np.minimum(edge / 0.3, 1))
        print("Generated", seed, flush=True)
    x = np.vstack(inputs).astype(float)
    y = np.concatenate(results)
    wt = np.concatenate(weights)
    beta = np.zeros(x.shape[1])
    betas = []
    for alpha in (1.0e-6, 1.0e-7, 1.0e-8):
        for _ in range(6):
            r = x @ beta - y
            w = wt / np.sqrt(1 + (r / 0.026) ** 2)
            a = x.T * w
            beta = np.linalg.solve(a @ x + alpha * len(y) * np.eye(x.shape[1]), a @ y)
        betas.append(beta.round(7).tolist())
    return betas


if __name__ == "__main__":
    bets = fit()
    Path(sys.argv[1]).write_text(json.dumps(bets, indent=2))
    print(np.round(bets, 3))
