"""Independent change of grid, thickness, shape, noise and signal polarity."""

import csv
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import ten_core
import ten_models
import ten_trial
import weave_trial
from elastic import Slab
from scipy.spatial.transform import Rotation
from scipy.special import ndtr

from trasluz.core.hashing import sha256_file
from trasluz.core.volume import Volume

SEEDS = tuple(range(11901, 11913))
CASES = ("thin_bright", "thin_dark", "thick_bright", "thick_dark")
LEVELS = (0.4, 0.5, 0.6)
METRICS = (*ten_trial.METRICS, "low", "high")


def scene(seed, case):
    if case not in CASES:
        raise ValueError("Unknown challenge")
    rng = np.random.default_rng([seed, 62])
    centre = rng.uniform(-0.85, 0.85, 3)
    thick = case.startswith("thick")
    h = 3.15 if thick else 1.55

    def field(x, y, z):
        x, y, z = x - centre[0], y - centre[1], z - centre[2]
        a = x - 1.25 * np.sin(z * 0.41 + y * 0.21)
        b = y - 0.6 * np.sin(z * 0.36)
        u = np.sqrt((a / 6.7) ** 2 + (b / 5.3) ** 2 + (z / 9.1) ** 2)
        # Two opposing rounded surfaces with a varying cleft. Their combined
        # signal is inverted for the second polarity, preserving the mid-level.
        cleft = abs(b + 0.21 * z) - (0.84 + 0.34 * np.cos(x * 0.56))
        f = ndtr((1 - u) * 6.1 / 0.33) * ndtr(cleft / 0.23)
        if case.endswith("dark"):
            return 0.79 - 0.58 * f
        return 0.15 + 0.70 * f

    def grid(spacing, angles):
        mat = np.eye(4)
        mat[:3, :3] = Rotation.from_euler("xyz", angles, degrees=True).as_matrix() @ np.diag(
            spacing
        )
        mat[:3, 3] = -mat[:3, :3] @ [14, 11, 4]
        return Volume(np.zeros((29, 23, 9)), mat)

    def sample(image, width):
        xyz = weave_trial._points(image)
        dz = width * image.direction[:, 2]
        clean = sum(field(*(xyz + dz * ((k + 0.5) / 15 - 0.5)).T) for k in range(15)) / 15
        clean = clean.reshape(image.shape)
        std = 0.036
        measured = clean + std * rng.standard_normal(image.shape)
        return Slab(image.with_data(measured), width, 1.0, std), clean

    main = grid([0.75, 1.05, 3.45], [0, 0, 0])
    other = grid([0.82, 1.1, 3.55], [81, 8, -12])
    ref, clean = sample(main, h)
    cross, _ = sample(other, h)
    affine = main.affine.copy()
    affine[:3, 2] /= ten_core.FACTOR
    latent = Volume(np.zeros((29, 23, 25)), affine)
    actual = field(*weave_trial._points(latent).T).reshape(latent.shape)
    return ref, [cross], np.moveaxis(actual, 2, 0), clean[:, :, 4]


def measure(seed):
    rows = []
    for case in CASES:
        ref, others, truth, clean = scene(seed, case)
        p = ten_core.prepare(ref, others)
        erased = ten_core.prepare(ten_trial.erase(ref, 4), others, hidden=(4,))
        inserted = np.broadcast_to((np.arange(len(truth)) % 3 != 0)[:, None, None], truth.shape)
        edges = inserted & (np.linalg.norm(np.gradient(truth), axis=0) >= 0.12)
        diagonal = np.linalg.norm(p.spacing * np.array(truth.shape))
        targets = [ten_trial.surface(truth + (0.5 - t), p.spacing) for t in LEVELS]
        if not edges.any() or not all(len(x) for x in targets):
            raise ValueError("Empty truth")
        for key in ten_models.METHODS:
            x = ten_models.estimate(p, key)
            y = ten_models.estimate(erased, key)
            held = y[12] if key == "linear" else erased.project(y)[4]
            error = abs(x - truth)
            s = [
                ten_trial.shape_errors(
                    target, ten_trial.surface(x + (0.5 - t), p.spacing), diagonal
                )
                for target, t in zip(targets, LEVELS, strict=True)
            ]
            rows.append(
                [
                    seed,
                    case,
                    key,
                    error[inserted].mean(),
                    error[edges].mean(),
                    abs(held - clean).mean(),
                    *s[1],
                    s[0][0],
                    s[2][0],
                ]
            )
    return rows


def receipt(path):
    return {
        "self": sha256_file(Path(__file__)),
        "pipeline": ten_trial.codes(),
        "table": sha256_file(path),
    }


def verify(folder):
    path = folder / "transfer.csv"
    if json.loads((folder / "transfer.json").read_bytes()) != receipt(path):
        raise ValueError("Changed transfer test")
    with path.open() as fp:
        rows = list(csv.DictReader(fp))
    index = {(int(r["seed"]), r["case"], r["method"]): r for r in rows}
    if len(index) != len(rows) or set(index) != {
        (s, c, m) for s in SEEDS for c in CASES for m in ten_models.METHODS
    }:
        raise ValueError("Incomplete transfer test")
    if any(not 0 <= float(row[k]) < np.inf for row in rows for k in METRICS):
        raise ValueError("Invalid score")
    return index


def run(folder):
    ten_trial.verify(folder)
    path = folder / "transfer.csv"
    stamp = ten_trial.codes(), sha256_file(Path(__file__))
    with path.open("x") as stream, ProcessPoolExecutor(max_workers=2) as pool:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(("seed", "case", "method", *METRICS))
        for rows in pool.map(measure, SEEDS):
            writer.writerows(rows)
            print("Scored", rows[0][0], flush=True)
    if stamp != (ten_trial.codes(), sha256_file(Path(__file__))):
        raise ValueError("Code changed")
    with (folder / "transfer.json").open("x") as stream:
        stream.write(json.dumps(receipt(path), indent=2) + "\n")
    verify(folder)


if __name__ == "__main__":
    run(Path(sys.argv[1]))
