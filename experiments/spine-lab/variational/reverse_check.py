"""Secondary synthetic check from known zero level sets to candidate triangles."""

import csv
import sys
from pathlib import Path

import gray_phantom
import numpy as np
import probe_cases
from benchmark_shell import acquisitions, shape
from compare_conditional import EXTRA, HERE, SIGNAL, TEST, quadrature, verify
from conditional import Conditional
from gray_fit import Trial
from guard_gray import Guarded, conservative

from trasluz.mesh import TriangleMesh
from trasluz.mesh.distance import distance_to_surface


def boundary(field, count=2048):
    """Bracket one sign change per nearly uniform solid angle around the world origin."""
    i = np.arange(count)
    z = 1 - 2 * (i + 0.5) / count
    r = np.sqrt(1 - z**2)
    phi = np.pi * (3 - np.sqrt(5)) * i
    rays = np.column_stack((r * np.cos(phi), r * np.sin(phi), z))
    lo, hi = np.zeros((count, 1)), np.full((count, 1), 24.0)
    if not (np.all(field(lo * rays) < 0) and np.all(field(hi * rays) > 0)):
        raise ValueError("Missing bracket")
    for _ in range(32):
        mid = (lo + hi) / 2
        inside = field(mid * rays)[:, None] < 0
        lo, hi = np.where(inside, mid, lo), np.where(inside, hi, mid)
    points = rays * ((lo + hi) / 2)
    if not np.all(np.abs(field(points)) < 1e-6):
        raise ValueError("Unresolved zero set")
    return points


def run(folder, destination):
    method = verify(folder)
    with (folder / "validation.csv").open() as file:
        expected = {
            (int(row["seed"]), row["condition"], row["method"]): row["mae"]
            for row in csv.DictReader(file)
        }
    with destination.open("x") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(("seed", "condition", "method", "reverse_mae", "reverse_p95"))
        for seed in TEST:
            for module, keys in ((gray_phantom, SIGNAL), (probe_cases, EXTRA[:2])):
                origin = shape(*module.label_map(seed))
                points = boundary(lambda x, module=module, seed=seed: module.distance(seed, x))
                areas = np.repeat(np.linalg.norm(origin.area_vectors(), axis=1) / 3, 3)
                scenarios = module.scenarios(seed)
                for key in keys:
                    views = list(acquisitions(scenarios[key]))
                    prepared = [conservative(v) for v in views]
                    fixed = np.zeros(len(origin.points), bool)
                    first = Trial(origin, views, fixed).previous()
                    delta, allowed, votes = Guarded(origin, prepared, fixed).edit(first)
                    parent = TriangleMesh(first.points + delta, first.triangles)
                    step = (
                        Conditional(origin, first, parent, votes, allowed, prepared)
                        .propose(method)
                        .step
                    )
                    new = TriangleMesh(parent.points + step, parent.triangles)
                    for name, mesh in (("A3", parent), (method, new)):
                        field = np.abs(module.distance(seed, quadrature(mesh)))
                        actual = np.average(field, weights=areas)
                        if abs(actual - float(expected[seed, key, name])) > 1e-10:
                            raise ValueError("Could not reproduce frozen comparison")
                        distance = distance_to_surface(points, mesh)
                        if not np.isfinite(distance).all():
                            raise ValueError("Invalid triangle distance")
                        writer.writerow(
                            (seed, key, name, distance.mean(), np.quantile(distance, 0.95))
                        )
            file.flush()
            print("Verified synthetic seed", seed, flush=True)


if __name__ == "__main__":
    run(HERE / "conditional-results", Path(sys.argv[1]))
