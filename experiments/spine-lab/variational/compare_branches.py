"""Select a branch rule once on synthetic development and challenge its tail errors."""

import csv
import json
import sys
from pathlib import Path
from statistics import fmean

import compare_conditional
import edge_cases
import gray_phantom
import numpy as np
import probe_cases
from benchmark_shell import shape
from branch_trial import NEGATIVE, measure
from branches import ARMS, CAP
from compare_gray import HERE
from elastic import BOUND
from reverse_check import boundary
from scipy.ndimage import gaussian_filter
from scipy.special import ndtr
from shell_phantom import _VIEWS, _grid
from stress_gray import controls

from trasluz.core.hashing import sha256_file

DEVELOP = tuple(range(1701, 1705))
TEST = tuple(range(1911, 1919))
BASIC = gray_phantom.SIGNAL + ("mirror", "oblique", "competing")
NEW = ("near", "far")
CANDIDATES = ("rank", "extend", "revisit")
SOURCES = (
    "branches.py",
    "branch_trial.py",
    "compare_branches.py",
    "edge_cases.py",
    "reverse_check.py",
)


def sources():
    return {**compare_conditional.sources(), **{k: sha256_file(HERE / k) for k in SOURCES}}


def mirrored(seed, clean):
    """Mirror both label bias and decoy about the target. Preserve noise and drift."""
    labels, affine = gray_phantom.label_map(seed)
    xyz, _ = _grid(labels.shape, (1, 1, 1), (0, 0, 0))
    x, y, z = xyz.T
    phase = np.random.default_rng([seed, 1]).uniform(0, 2 * np.pi)
    jitter = 0.72 * np.sin(y / 4 + phase) + 0.48 * np.sin((x + z) / 5 - phase)
    labels = (gray_phantom.distance(seed, xyz) < -jitter).reshape(labels.shape).astype("u1")
    views = []
    for i, (size, pitch, centre, contrast) in enumerate(_VIEWS):
        xyz, grid = _grid(size, pitch, centre)
        axis = np.argmax(pitch)
        blur = 0.50 / np.array(pitch)
        blur[axis] = 0
        x, y, z = xyz.T
        bias = 1 + 0.08 * np.sin(x / 12 + y / 22 + i) + 0.04 * np.cos(z / 10)
        rival = np.zeros(len(xyz))
        for t in (np.arange(8) + 0.5) / 8 - 0.5:
            rival += ndtr((gray_phantom.distance(seed, xyz + t * grid[:3, axis]) + 2) / 0.25) / 8
        added = 1.6 * contrast * bias.reshape(size) * gaussian_filter(rival.reshape(size), blur)
        views.append(((clean[i][0] + added).astype("f"), grid))
    return (labels, affine), views


def evaluate(seed, challenge):
    for module in (gray_phantom, probe_cases) + ((edge_cases,) if challenge else ()):
        origin = shape(*module.label_map(seed))
        truth = boundary(lambda x, seed=seed, module=module: module.distance(seed, x))
        scenarios = module.scenarios(seed)
        if module is gray_phantom:
            scenarios.update(controls(seed))
            labels, pairs = mirrored(seed, scenarios["clean"])
            yield from measure(seed, "mirror", module, shape(*labels), pairs, truth)
        for key, pairs in scenarios.items():
            yield from measure(seed, key, module, origin, pairs, truth)


def summary(rows, challenge):
    seeds = TEST if challenge else DEVELOP
    signal = BASIC + (NEW if challenge else ())
    keys = signal + (NEGATIVE if challenge else NEGATIVE[:-1])
    expected = {(i, k, m) for i in seeds for k in keys for m in ARMS}
    if (
        len(rows) != len(expected)
        or {(int(r["seed"]), r["case"], r["method"]) for r in rows} != expected
    ):
        raise ValueError("Missing paired cases")
    metrics = ("mae", "tail", "p95", "harm", "reverse")
    result = {}
    for method in ARMS:
        arm = [r for r in rows if r["method"] == method]
        seen = [r for r in arm if r["case"] in signal]
        if not all(
            0 <= float(r["new"]) <= float(r["moved"]) <= 1
            and 0 <= float(r["peak"]) <= CAP + 1e-9
            and 0 <= float(r["total"]) <= BOUND
            and 0.6 <= float(r["margin"]) <= 1 + 1e-9
            for r in arm
        ) or not all(0 <= float(r[k]) < np.inf for k in metrics for r in seen):
            raise ValueError("Invalid paired metric")
        means = {k: fmean(float(r[k]) for r in seen) for k in metrics}
        rival = [r for r in seen if r["case"] in ("decoy", "mirror")]
        means["rival"] = fmean(float(r["tail"]) for r in rival)
        means["score"] = (
            means["mae"] + 0.30 * means["tail"] + 0.10 * means["harm"] + 0.20 * means["reverse"]
        )
        means["passed"] = all(float(r["moved"]) == 0 for r in arm if r["case"] in NEGATIVE)
        result[method] = means
    return result


def choose(rows):
    metrics = summary(rows, False)
    return min((m for m in CANDIDATES if metrics[m]["passed"]), key=lambda m: metrics[m]["score"])


def passed(choice, rows):
    metrics = summary(rows, True)
    return metrics[choice]["passed"] and all(
        metrics[choice][k] < metrics["rank"][k]
        for k in ("mae", "tail", "score", "reverse", "rival")
    )


def verify(folder):
    batches = []
    code = sources()
    for stage in ("development", "validation"):
        path = folder / (stage + ".csv")
        with path.open() as f:
            batches.append(list(csv.DictReader(f)))
        if stage == "development":
            choice = choose(batches[0])
        proof = json.loads((folder / (stage + ".json")).read_bytes())
        if proof != {"method": choice, "code": code, "table": sha256_file(path)}:
            raise ValueError("Stale experiment")
    if not passed(choice, batches[1]):
        raise ValueError("Validation failed")
    return choice


def run(folder):
    folder.mkdir(mode=0o700)
    code = sources()
    for stage, seeds in (("development", DEVELOP), ("validation", TEST)):
        path = folder / (stage + ".csv")
        rows = []
        with path.open("x") as file:
            writer = None
            for seed in seeds:
                for row in evaluate(seed, stage == "validation"):
                    if writer is None:
                        writer = csv.DictWriter(file, fieldnames=list(row), lineterminator="\n")
                        writer.writeheader()
                    rows.append(row)
                    writer.writerow(row)
                file.flush()
                print(stage, seed, flush=True)
        if code != sources():
            raise ValueError("Experiment changed")
        if stage == "development":
            choice = choose(rows)
            print("Frozen", choice, flush=True)
            if choice == "rank":
                return
        elif not passed(choice, rows):
            print("Rejected", choice, flush=True)
            return
        proof = {"method": choice, "code": code, "table": sha256_file(path)}
        (folder / (stage + ".json")).write_text(json.dumps(proof, indent=2) + "\n")
    print("Verified", verify(folder))


if __name__ == "__main__":
    run(Path(sys.argv[1]))
