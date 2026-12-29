"""Conservative follow-up to the smooth-texture challenge. Synthetic acceptance only."""

import csv
import hashlib
import json
import sys
from dataclasses import replace
from pathlib import Path
from statistics import fmean

import bayes_gray
import elastic
import numpy as np
from benchmark_shell import acquisitions, shape
from compare_gray import HERE, metrics, signatures
from gray_fit import Trial
from gray_phantom import NULL, SIGNAL, distance, label_map, scenarios
from stress_gray import controls, long_lag, neighbours

from trasluz.mesh import TriangleMesh

SEEDS = tuple(range(851, 859))
HOLDOUT = tuple(range(961, 969))
CONTROLS = NULL + ("independent", "shared")
METHOD = "A3"


def sources():
    return {
        **signatures(),
        **{
            k: hashlib.sha256((HERE / k).read_bytes()).hexdigest()
            for k in ("stress_gray.py", "guard_gray.py")
        },
    }


def conservative(view):
    """Inflate the scale when the short-lag estimate collapses.

    A three-trace equicorrelated mean has variance inflation 1 + 2*rho.
    The two noise estimates are proxies. Their ratio is not a calibrated
    correlation estimate, especially near texture and anatomy.
    """
    longer = long_lag(view)
    if longer.noise <= 1.5 * view.noise:
        return longer, True
    proxy = 1 - (view.noise / longer.noise) ** 2
    return replace(longer, noise=longer.noise * np.sqrt(1 + 2 * proxy)), False


def preserve_both(origin, previous, delta):
    """Bound cumulative rotation even if each individual edit is admissible."""
    initial = origin.area_vectors()
    parent = previous.area_vectors()
    baseline = np.einsum("ij,ij->i", initial, parent)
    if not np.all(baseline > 0):
        raise ValueError("Parent already reverses an original face")
    lower = np.minimum(0.5 * baseline, 0.35 * np.sum(initial**2, axis=1))
    result = delta.copy()
    for _ in range(30):
        result = elastic.preserve_faces(previous, result)
        bad = np.zeros(len(initial), dtype=bool)
        for scale in (1.0, 0.5, 0.25):
            mesh = TriangleMesh(previous.points + scale * result, previous.triangles)
            bad |= np.einsum("ij,ij->i", initial, mesh.area_vectors()) < lower
        if not bad.any():
            return result
        result[np.unique(previous.triangles[bad])] *= 0.5
    raise ValueError("Unable to preserve cumulative orientation")


class Guarded(Trial):
    def __init__(self, origin, prepared, locked):
        super().__init__(origin, [view for view, _ in prepared], locked)
        votes = [
            elastic.observations(origin, self.normal, [v], locked, bayes_gray.match, pool=pool)[0]
            for v, pool in prepared
        ]
        self.cache["A"] = votes
        self.adjacent = neighbours(self.edges, votes)
        self.locked = locked | ~self.adjacent

    def edit(self, previous):
        delta, allowed, votes = self.proposal("A", previous)
        return preserve_both(self.origin, previous, delta), allowed, votes


def evaluate(seed):
    origin = shape(*label_map(seed))
    areas = np.linalg.norm(origin.area_vectors(), axis=1)
    truth = np.abs(distance(seed, origin.points[origin.triangles].mean(1)))
    locked = np.zeros(len(origin.points), bool)
    for key, pairs in (scenarios(seed) | controls(seed)).items():
        views = list(acquisitions(pairs))
        base = Trial(origin, views, locked)
        previous = base.previous()
        trial = Guarded(origin, [conservative(v) for v in views], locked)
        for method in ("prior", "A", METHOD):
            if method == "prior":
                delta = np.zeros_like(previous.points)
            else:
                if method == "A":
                    delta, allowed, _ = base.proposal(method, previous)
                else:
                    delta, allowed, _ = trial.edit(previous)
                if delta[~allowed].any() or np.linalg.norm(delta, axis=1).max() > elastic.BOUND:
                    raise ValueError("Unsupported move")
            result = TriangleMesh(previous.points + delta, previous.triangles)
            scores = metrics(seed, origin, result, truth, areas)
            changed = float(np.mean(np.linalg.norm(delta, axis=1) > 1e-6))
            yield dict(seed=seed, condition=key, method=method, changed=changed, **scores)


def accepted(rows, seeds):
    expected = {(i, c, m) for i in seeds for c in SIGNAL + CONTROLS for m in ("prior", "A", METHOD)}
    observed = {(r["seed"], r["condition"], r["method"]) for r in rows}
    if expected != observed or len(rows) != len(expected):
        raise ValueError("Incomplete paired stress results")
    arm = [r for r in rows if r["method"] == METHOD]

    def mean(key, method):
        return fmean(r["mae"] for r in rows if r["condition"] == key and r["method"] == method)

    return all(
        r["flips"] == 0
        and r["peak"] <= elastic.BOUND
        and (r["condition"] not in ("flat", "ramp") or r["moved"] == 0)
        and (r["condition"] not in CONTROLS or r["changed"] <= 0.005)
        for r in arm
    ) and all(mean(k, METHOD) < mean(k, "prior") for k in SIGNAL)


def run(folder):
    folder.mkdir(mode=0o700)
    code = sources()
    for phase, seeds in (("development", SEEDS), ("validation", HOLDOUT)):
        rows = []
        with (folder / (phase + ".csv")).open("x") as f:
            writer = None
            for seed in seeds:
                for row in evaluate(seed):
                    if writer is None:
                        writer = csv.DictWriter(f, fieldnames=list(row), lineterminator="\n")
                        writer.writeheader()
                    writer.writerow(row)
                    rows.append(row)
                f.flush()
                print("Scored synthetic seed", seed, flush=True)
        if code != sources():
            raise ValueError("Code changed")
        if not accepted(rows, seeds):
            print("Rejected in", phase)
            return
        proof = {"method": METHOD, "phase": phase, "code": code}
        (folder / (phase + ".json")).write_text(json.dumps(proof, indent=2) + "\n")
        print("Passed", phase, flush=True)


if __name__ == "__main__":
    run(Path(sys.argv[1]))
