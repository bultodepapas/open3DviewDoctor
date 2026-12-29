"""Secondary hypothesis after the long-profile experiment. All variants share rank."""

import csv
import json
import sys
from pathlib import Path
from statistics import fmean

import compare_branches
import edge_cases
import gray_phantom
import numpy as np
import probe_cases
from benchmark_shell import acquisitions, shape
from branch_trial import NEGATIVE, prepare
from branches import CAP, Pass
from compare_conditional import quadrature, worst
from compare_gray import HERE
from conditional import path_margins
from elastic import BOUND
from guard_gray import conservative
from mixed_noise import adaptive
from reverse_check import boundary
from stress_gray import controls

from trasluz.core.hashing import sha256_file
from trasluz.mesh import TriangleMesh
from trasluz.mesh.distance import distance_to_surface

SEEDS = tuple(range(2161, 2169))
ARMS = ("rank", "revisit", "mixed")
NULL = NEGATIVE + ("drift",)
SIGNAL = compare_branches.BASIC + compare_branches.NEW


def sources():
    return {
        **compare_branches.sources(),
        **{k: sha256_file(HERE / k) for k in ("mixed_noise.py", "validate_mixed.py")},
    }


def drift(seed, views):
    """Bright additive bias varying along both axes with independent noise."""
    rng = np.random.default_rng([seed, 7])
    result = []
    for frame, affine in views:
        xyz = np.indices(frame.shape).reshape(3, -1).T @ affine[:3, :3].T + affine[:3, 3]
        x, y, z = xyz.T
        background = 145 + 38 * np.sin(x / 7) + 33 * np.cos(z / 6) + 30 * np.sin(y / 5)
        result.append(
            ((background.reshape(frame.shape) + rng.normal(0, 3, frame.shape)).astype("f"), affine)
        )
    return result


def evaluate(seed):
    for module in (gray_phantom, probe_cases, edge_cases):
        origin = shape(*module.label_map(seed))
        area = np.repeat(np.linalg.norm(origin.area_vectors(), axis=1) / 3, 3)
        truth = boundary(lambda x, seed=seed, module=module: module.distance(seed, x))
        scenes = module.scenarios(seed)
        if module is gray_phantom:
            scenes.update(controls(seed))
            scenes["drift"] = drift(seed, scenes["clean"])
            reflected, scenes["mirror"] = compare_branches.mirrored(seed, scenes["clean"])
        for case, pairs in scenes.items():
            if case == "mirror":
                origin = shape(*reflected)
                area = np.repeat(np.linalg.norm(origin.area_vectors(), axis=1) / 3, 3)
            standard = prepare(origin, pairs)
            views = [adaptive(v) for v in acquisitions(pairs)]
            same = all(
                a.noise == b[0].noise
                for a, b in zip(views, [conservative(v) for v in acquisitions(pairs)], strict=True)
            )
            alternate = (
                standard
                if same
                else Pass(standard.references, views, standard.protected, standard.old)
            )
            before = standard.before
            for method, state in zip(ARMS, (None, standard, alternate), strict=True):
                step = np.zeros_like(before.points)
                if state is not None:
                    action = state.edit("revisit")
                    step = action.step
                    if np.any(step[~action.permitted]):
                        raise ValueError("Blocked edit")
                if not np.all(path_margins(standard.references, before, step) >= 0.6):
                    raise ValueError("Path constraint")
                candidate = TriangleMesh(before.points + step, before.triangles)
                move = np.linalg.norm(step, axis=1)
                if move.max() > CAP + 1e-9 or np.any(
                    np.linalg.norm(candidate.points - origin.points, axis=1) > BOUND
                ):
                    raise ValueError("Motion constraint")
                row = {
                    "seed": seed,
                    "case": case,
                    "method": method,
                    "moved": float(np.mean(move > 1e-6)),
                }
                if case in NULL:
                    yield dict(row, mae="", tail="", reverse="", p95="")
                    continue
                e = np.abs(module.distance(seed, quadrature(candidate)))
                order = np.argsort(e)
                q = e[order[np.searchsorted(np.cumsum(area[order]), 0.95 * area.sum())]]
                yield dict(
                    row,
                    mae=float(np.average(e, weights=area)),
                    tail=worst(e, area),
                    reverse=float(distance_to_surface(truth, candidate).mean()),
                    p95=float(q),
                )


def accepted(rows):
    expected = {(s, c, m) for s in SEEDS for c in SIGNAL + NULL for m in ARMS}
    if (
        len(rows) != len(expected)
        or {(int(r["seed"]), r["case"], r["method"]) for r in rows} != expected
    ):
        raise ValueError("Incomplete noise trial")

    def mean(method, cases, key):
        return fmean(float(r[key]) for r in rows if r["method"] == method and r["case"] in cases)

    return all(
        float(r["moved"]) == 0 for r in rows if r["case"] in NULL and r["method"] == "mixed"
    ) and all(
        mean("mixed", cases, key) < mean("revisit", cases, key)
        for cases in (SIGNAL, ("near", "far"))
        for key in ("mae", "tail", "reverse")
    )


def verify(folder):
    path = folder / "validation.csv"
    proof = json.loads((folder / "validation.json").read_bytes())
    with path.open() as f:
        if not accepted(list(csv.DictReader(f))) or proof != {
            "method": "mixed",
            "code": sources(),
            "table": sha256_file(path),
        }:
            raise ValueError("Changed noise study")
    return "mixed"


def run(folder):
    folder.mkdir(mode=0o700)
    code = sources()
    rows = []
    path = folder / "validation.csv"
    with path.open("x") as file:
        writer = None
        for seed in SEEDS:
            for row in evaluate(seed):
                if writer is None:
                    writer = csv.DictWriter(file, fieldnames=list(row), lineterminator="\n")
                    writer.writeheader()
                writer.writerow(row)
                rows.append(row)
            file.flush()
            print("Secondary trial", seed, flush=True)
    if code != sources() or not accepted(rows):
        raise ValueError("Rejected")
    (folder / "validation.json").write_text(
        json.dumps({"method": "mixed", "code": code, "table": sha256_file(path)}, indent=2) + "\n"
    )
    print("Verified", verify(folder))


if __name__ == "__main__":
    run(Path(sys.argv[1]))
