"""One locked confirmatory comparison against both predecessors on fresh seeds."""

import csv
import json
import sys
from pathlib import Path

import compare_branches
import compare_weak as weak
import edge_cases
import gray_phantom
import numpy as np
import probe_cases
import unanimous
import weak_cases
from benchmark_shell import acquisitions, shape
from branch_trial import prepare
from branches import Pass
from compare_conditional import quadrature, worst
from compare_gray import HERE
from conditional import path_margins
from elastic import BOUND
from mixed_noise import adaptive
from paired_stats import summarize
from reverse_check import boundary
from stress_gray import controls
from validate_mixed import drift
from weak_surface import Weak

from trasluz.core.hashing import sha256_file
from trasluz.mesh import TriangleMesh
from trasluz.mesh.distance import distance_to_surface

SEEDS = tuple(range(3451, 3463))
ARMS = ("mixed", "covered", "unanimous")
SIGNAL = weak.SIGNAL
NULL = weak.NEGATIVE


def sources():
    return {
        **weak.sources(),
        **{k: sha256_file(HERE / k) for k in ("unanimous.py", "compare_unanimous.py")},
    }


def evaluate(seed):
    for m in (gray_phantom, probe_cases, edge_cases, weak_cases):
        origin = shape(*m.label_map(seed))
        truth = boundary(lambda x, seed=seed, m=m: m.distance(seed, x))
        scenes = m.scenarios(seed)
        if m is gray_phantom:
            scenes.update(controls(seed))
            scenes["drift"] = drift(seed, scenes["clean"])
            reflected, scenes["mirror"] = compare_branches.mirrored(seed, scenes["clean"])
        for c, pairs in scenes.items():
            if c == "mirror":
                origin = shape(*reflected)
            area = np.repeat(np.linalg.norm(origin.area_vectors(), axis=1) / 3, 3)
            rank = prepare(origin, pairs)
            views = [adaptive(v) for v in acquisitions(pairs)]
            parent = Pass(rank.references, views, rank.protected, rank.old).edit("revisit")
            eight = TriangleMesh(rank.before.points + parent.step, origin.triangles)
            refs = (*rank.references, eight)
            secondary = Weak(
                refs, views, rank.protected, parent.permitted | parent.dual.any(0)
            ).edit("stable")
            end = unanimous.correct(refs, parent.votes, parent.permitted, rank.protected)
            use, delta = unanimous.combine(refs, end, secondary.allowed, secondary.step)
            nine = TriangleMesh(eight.points + secondary.step * use[:, None], origin.triangles)
            ten = TriangleMesh(eight.points + delta, origin.triangles)
            if not np.all(path_margins(refs, eight, delta) >= 0.60) or np.any(
                parent.permitted & secondary.allowed
            ):
                raise ValueError("Invalid path or overlap")
            for method, mesh in zip(ARMS, (eight, nine, ten), strict=True):
                peak = float(np.linalg.norm(mesh.points - eight.points, axis=1).max())
                if not peak <= 0.20000001 or not np.all(
                    np.linalg.norm(mesh.points - origin.points, axis=1) <= BOUND
                ):
                    raise ValueError("Bound exceeded")
                row = {"seed": seed, "case": c, "method": method, "peak": peak}
                if c in NULL:
                    yield dict(row, mae="", reverse="", tail="", harm="")
                    continue
                err = np.abs(m.distance(seed, quadrature(mesh)))
                if method == "mixed":
                    start = err
                yield dict(
                    row,
                    mae=float(np.average(err, weights=area)),
                    reverse=float(distance_to_surface(truth, mesh).mean()),
                    tail=worst(err, area),
                    harm=worst(np.maximum(err - start, 0), area),
                )


def validate(rows):
    index = {(int(r["seed"]), r["case"], r["method"]): r for r in rows}
    expected = {(s, c, m) for s in SEEDS for c in SIGNAL + NULL for m in ARMS}
    if len(rows) != len(expected) or set(index) != expected:
        raise ValueError("Incomplete comparison")
    for (_, c, m), row in index.items():
        peak = float(row["peak"])
        if not 0 <= peak <= 0.20000001 or (c in NULL or m == "mixed") and peak != 0:
            raise ValueError("Invalid motion")

    def comparison(m, k):
        return summarize(*(weak.matrix(index, a, SIGNAL, k, SEEDS) for a in (m, "unanimous")))

    stats = {m: {k: comparison(m, k) for k in weak.METRICS} for m in ARMS[:2]}
    if not all(
        s["mae"]["p_sign"] < 0.05
        and s["mae"]["ci95_pct"][0] > 0
        and s["reverse"]["reduction_pct"] > 0
        and s["tail"]["reduction_pct"] > 0
        for s in stats.values()
    ):
        raise ValueError("No confirmatory improvement")
    return stats


def proof(folder):
    path = folder / "validation.csv"
    with path.open() as f:
        stats = validate(list(csv.DictReader(f)))
    return {"code": sources(), "table": sha256_file(path), "stats": stats, "method": "unanimous"}


def verify(folder):
    if proof(folder) != json.loads((folder / "validation.json").read_bytes()):
        raise ValueError("Changed confirmation")
    return "unanimous"


def full_seed(seed):
    return list(evaluate(seed))


def run(folder):
    from concurrent.futures import ProcessPoolExecutor

    folder.mkdir(mode=0o700)
    code = sources()
    with (folder / "validation.csv").open("x") as f, ProcessPoolExecutor(max_workers=2) as pool:
        writer = None
        for seed, rows in zip(SEEDS, pool.map(full_seed, SEEDS), strict=True):
            for row in rows:
                if writer is None:
                    writer = csv.DictWriter(f, fieldnames=list(row), lineterminator="\n")
                    writer.writeheader()
                writer.writerow(row)
            f.flush()
            print("Checked", seed, flush=True)
    if code != sources():
        raise ValueError("Sources changed")
    (folder / "validation.json").write_text(json.dumps(proof(folder), indent=2) + "\n")
    print("Verified", verify(folder))


if __name__ == "__main__":
    run(Path(sys.argv[1]))
