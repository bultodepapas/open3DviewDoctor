"""Repeat the two failed controls plus fresh samples of correlated texture."""

import csv
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import gray_phantom
import numpy as np
import unanimous
from benchmark_shell import acquisitions, shape
from branch_trial import prepare
from branches import Pass
from mixed_noise import adaptive
from stress_gray import controls
from weak_surface import Weak

from trasluz.mesh import TriangleMesh

SEEDS = (3114, 3119, *range(3701, 3749))


def check(seed):
    origin = shape(*gray_phantom.label_map(seed))
    pairs = controls(seed)["shared"]
    rank = prepare(origin, pairs)
    views = [adaptive(v) for v in acquisitions(pairs)]
    start = Pass(rank.references, views, rank.protected, rank.old).edit("revisit")
    mesh = TriangleMesh(rank.before.points + start.step, origin.triangles)
    refs = (*rank.references, mesh)
    signal = Weak(refs, views, rank.protected, start.permitted | start.dual.any(0)).edit("stable")
    edit = unanimous.correct(refs, start.votes, start.permitted, rank.protected)
    _, step = unanimous.combine(refs, edit, signal.allowed, signal.step)
    return (
        seed,
        unanimous.coverage(mesh, signal.allowed),
        int(np.any(signal.step)),
        int(np.any(step)),
    )


if __name__ == "__main__":
    with Path(sys.argv[1]).open("x") as f, ProcessPoolExecutor(max_workers=2) as pool:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(("seed", "area_share", "old_move", "new_move"))
        rows = list(pool.map(check, SEEDS))
        writer.writerows(rows)
        print("With and without veto", sum(r[-1] for r in rows), sum(r[-2] for r in rows))
