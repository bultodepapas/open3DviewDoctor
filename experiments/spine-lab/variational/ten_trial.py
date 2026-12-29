"""Paired experiment. Compare ten frozen readers on intensities and 3-D boundaries."""

import csv
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np
import ten_core
import ten_models
import ten_scenes
from scipy.spatial import cKDTree

from trasluz.core.hashing import sha256_file

HERE = Path(__file__).resolve().parent
DEV = (11001, 11002)
TEST = tuple(range(11531, 11543))
METRICS = ("inserted", "edge", "hidden", "surface", "tail")
FILES = (
    "ten_core.py",
    "ten_models.py",
    "ten_motion.py",
    "ten_statistics.py",
    "ten_pde.py",
    "ten_spectral.py",
    "ten_scenes.py",
    "ten_trial.py",
    "weave_trial.py",
    "weave.py",
    "fusion_volume.py",
    "elastic.py",
    "paired_stats.py",
    "simultaneous.py",
)


def codes():
    return {name: sha256_file(HERE / name) for name in FILES}


def surface(x, pitch):
    """Subvoxel isovalue crossings of all grid edges, in physical grid coordinates."""
    points = []
    for axis in range(3):
        lo = tuple(slice(None, -1) if i == axis else slice(None) for i in range(3))
        hi = tuple(slice(1, None) if i == axis else slice(None) for i in range(3))
        a, b = x[lo], x[hi]
        ix = np.nonzero((a >= 0.5) != (b >= 0.5))
        pos = np.column_stack(ix).astype(float)
        pos[:, axis] += (0.5 - a[ix]) / (b[ix] - a[ix])
        points.append(pos * pitch)
    return np.concatenate(points)


def shape_errors(reference, estimate, diagonal):
    if not len(reference) or not len(estimate):
        penalty = float(diagonal) if len(reference) != len(estimate) else 0.0
        return penalty, penalty
    a = cKDTree(reference).query(estimate)[0]
    b = cKDTree(estimate).query(reference)[0]
    return float(0.5 * (a.mean() + b.mean())), float(
        max(np.quantile(a, 0.95), np.quantile(b, 0.95))
    )


def erase(ref, idx):
    x = ref.image.data.copy()
    x[:, :, idx] = np.nan
    return replace(ref, image=ref.image.with_data(x))


def experiment(seed, case):
    ref, others, truth, clean = ten_scenes.scene(seed, case)
    k = ten_scenes.MIDDLE
    p = ten_core.prepare(ref, others)
    missing = ten_core.prepare(erase(ref, k), others, hidden=(k,))
    data = np.moveaxis(truth.data, 2, 0)
    if not (np.allclose(p.affine, truth.affine) and np.array_equal(p.affine, missing.affine)):
        raise ValueError("Different physical grid")
    insert = np.broadcast_to(
        (np.arange(len(data)) % ten_core.FACTOR != 0)[:, None, None], data.shape
    )
    edge = insert & (np.linalg.norm(np.gradient(data), axis=0) >= 0.12)
    target = surface(data, p.spacing)
    if (case in ten_scenes.CASES) != bool(len(target) and edge.any()):
        raise ValueError("Invalid test field")
    diagonal = np.linalg.norm(p.spacing * np.array(data.shape))
    for key in ten_models.METHODS:
        x = ten_models.estimate(p, key)
        hidden = ten_models.estimate(missing, key)
        # Linear interpolation predicts the middle acquired plane from its neighbours.
        pred = hidden[k * ten_core.FACTOR] if key == "linear" else missing.project(hidden)[k]
        err = abs(x - data)
        contour = surface(x, p.spacing)
        surf, tail = shape_errors(target, contour, diagonal)
        yield {
            "seed": seed,
            "case": case,
            "method": key,
            "inserted": float(err[insert].mean()),
            "edge": float(err[edge].mean()) if edge.any() else "",
            "hidden": float(abs(pred - clean[:, :, k]).mean()),
            "surface": surf if len(target) else "",
            "tail": tail if len(target) else "",
            "crossings": len(contour),
            "max_change": float(abs(x - p.pilot).max()),
        }


def measure(seed):
    return [r for case in (*ten_scenes.CASES, *ten_scenes.CONTROLS) for r in experiment(seed, case)]


def check(rows, seeds):
    index = {(int(r["seed"]), r["case"], r["method"]): r for r in rows}
    expected = {
        (s, c, m)
        for s in seeds
        for c in (*ten_scenes.CASES, *ten_scenes.CONTROLS)
        for m in ten_models.METHODS
    }
    if len(ten_models.MODELS) != 10 or len(rows) != len(expected) or set(index) != expected:
        raise ValueError("Missing condition or method")
    for (_, case, m), r in index.items():
        if int(r["crossings"]) < 0 or (m == "fusion" and float(r["max_change"]) != 0):
            raise ValueError("Invalid baseline")
        for key in (*METRICS, "max_change"):
            if case in ten_scenes.CONTROLS and key in ("edge", "surface", "tail"):
                if r[key] != "":
                    raise ValueError("No boundary on this control")
            elif not 0 <= float(r[key]) < np.inf:
                raise ValueError("Invalid error")
    return index


def verify(folder):
    receipt = json.loads((folder / "receipt.json").read_bytes())
    table = folder / "scores.csv"
    if receipt != {"code": codes(), "sha256": sha256_file(table), "seeds": list(TEST)}:
        raise ValueError("Changed experiment")
    with table.open() as stream:
        return check(list(csv.DictReader(stream)), TEST)


def run(folder):
    folder.mkdir(mode=0o700)
    code = codes()
    table = folder / "scores.csv"
    with ProcessPoolExecutor(max_workers=3) as jobs, table.open("x") as stream:
        writer = None
        for rows in jobs.map(measure, TEST):
            check(rows, (rows[0]["seed"],))
            if writer is None:
                writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
                writer.writeheader()
            writer.writerows(rows)
            stream.flush()
            print("Scored", rows[0]["seed"], flush=True)
    if code != codes():
        raise ValueError("Model changed")
    (folder / "receipt.json").write_text(
        json.dumps({"code": code, "sha256": sha256_file(table), "seeds": TEST}, indent=2) + "\n"
    )
    verify(folder)


if __name__ == "__main__":
    run(Path(sys.argv[1]))
