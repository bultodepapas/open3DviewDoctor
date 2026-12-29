"""Retrospective replay on version 16 parents plus fresh sparse strip challenges."""

import csv
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import compare_fusion as base
import consensus
import fusion
import fusion_parent
import fusion_phantom
import hybrid
import margins
import numpy as np
from benchmark_shell import shape
from compare_conditional import quadrature, worst
from compare_gray import HERE
from conditional import path_margins
from elastic import BOUND
from margin_score import score
from paired_stats import summarize

from trasluz.core.hashing import sha256_file
from trasluz.mesh import TriangleMesh

RULE = "shrinkage"
METHODS = ("fifteen", "repeat", "sharp", "patchwise", RULE)
FRESH = tuple(range(10061, 10073))
KEYS = ("plane", "mae", "harm", "moved", "fallback", "peak")
CASES = base.base.SIGNAL + base.base.NULL
NEW = fusion_phantom.SIGNAL + fusion_phantom.NULL
EMPTY = base.NULL


def sources():
    return {
        **base.sources(),
        **{
            name: sha256_file(HERE / name)
            for name in (
                "compare_consensus.py",
                "consensus.py",
                "hybrid.py",
                "fusion-results/validation.json",
            )
        },
    }


def cases(cache, seed):
    if seed not in FRESH:
        for module, name, _, *values in fusion_parent.load(cache, seed):
            # Recover the simulator with its own signed field.
            yield module, name, values
    else:
        origin = shape(*fusion_phantom.label_map(seed))
        for name, pairs in fusion_phantom.scenarios(seed).items():
            values = fusion_parent.complete(*fusion_parent.fresh(origin, pairs))
            refs, views, fixed, raw, dual, extra, test = values
            # Oblique stripes of unavailable vertices simulate broad bands
            # of protected surface. The reference and scores stay unchanged.
            rng = np.random.default_rng([seed, 219])
            axis = rng.standard_normal(3)
            distance = origin.points @ (axis / np.linalg.norm(axis))
            fixed = fixed | (((distance + rng.uniform(0, 8)) % 8) < 3)
            import twin

            active = twin.readings(raw, dual, extra, fixed)[-1]
            test = np.where(active[..., None], test, 0)
            yield fusion_phantom, name, (refs, views, fixed, raw, dual, extra, test)


def evaluate(args):
    cache, seed = args
    records = []
    for module, name, values in cases(cache, seed):
        refs, views, fixed, raw, dual, extra, test = values
        origin, before = refs[0], refs[-1]
        model = fusion.Model(
            refs,
            raw,
            dual,
            extra,
            test,
            fixed,
            *fusion.sample(refs, views, raw, dual, extra, test, fixed),
        )

        def field(x, mod=module):
            return mod.distance(seed, x)

        weights = np.repeat(np.linalg.norm(origin.area_vectors(), axis=1) / 3, 3)
        start = abs(field(quadrature(before)))
        strict = model.edit("sharp")
        for method in METHODS:
            extra_rate = 0.0
            if method == "fifteen":
                step = np.zeros_like(before.points)
            else:
                proposal = (
                    consensus.edit(model, method)
                    if method == RULE
                    else hybrid.edit(model, method)
                    if method == "patchwise"
                    else model.edit(method)
                )
                step = proposal.step
                margins.verify(refs, proposal, step)
                if step[fixed].any() or step[~model.prior.support].any():
                    raise ValueError("Escaped protection")
                if method == RULE:
                    extra_rate = float(np.mean((~strict.allowed) & proposal.allowed))
            mesh = TriangleMesh(before.points + step, origin.triangles)
            if (
                path_margins(refs, before, step).min() < 0.60
                or np.linalg.norm(mesh.points - origin.points, axis=1).max() > BOUND
            ):
                raise ValueError("Path or total cap")
            change = np.linalg.norm(step, axis=1)
            err = abs(field(quadrature(mesh)))
            metrics = (
                ("", "", "")
                if name in EMPTY
                else (
                    score(mesh, [v.image for v in views], field),
                    float(np.average(err, weights=weights)),
                    worst(np.maximum(err - start, 0), weights),
                )
            )
            records.append(
                [
                    seed,
                    name,
                    method,
                    *metrics,
                    float(np.mean(change > 1e-6)),
                    extra_rate,
                    float(change.max()),
                ]
            )
    return records


def verify_rows(rows):
    index = {(int(r["seed"]), r["case"], r["method"]): r for r in rows}
    expected = {
        (s, c, m)
        for s in (*base.TEST, *FRESH)
        for c in (NEW if s in FRESH else CASES)
        for m in METHODS
    }
    if len(index) != len(rows) or set(index) != expected:
        raise ValueError("Unmatched replay")
    for (s, c, m), r in index.items():
        p = float(r["peak"])
        if (
            not 0 <= p <= consensus.CAP + 1e-8
            or not 0 <= float(r["fallback"]) <= 1
            or not 0 <= float(r["moved"]) <= 1
        ):
            raise ValueError("Invalid displacement")
        if (c in EMPTY or m == "fifteen") and (p or float(r["moved"]) or float(r["fallback"])):
            raise ValueError("Control motion")
        if c in EMPTY and any(r[k] for k in KEYS[:3]):
            raise ValueError("Control scored")
    results = {}
    for name, seeds, conditions in (
        ("replay", base.TEST, base.base.SIGNAL),
        ("strips", FRESH, fusion_phantom.SIGNAL),
    ):
        stats = {}
        for k in KEYS[:3]:
            a = base.matrix(index, RULE, k, conditions, seeds)
            stats[k] = {}
            for m in METHODS[:-1]:
                b = base.matrix(index, m, k, conditions, seeds)
                if b.mean() > 0:
                    stats[k][m] = summarize(b, a)
        if any(stats[k]["fifteen"]["reduction_pct"] <= 0 for k in KEYS[:2]):
            raise ValueError("No gain over the parent")
        if stats["harm"]["repeat"]["reduction_pct"] <= 0:
            raise ValueError("Higher local worsening than repeating the parent")
        rate = base.matrix(index, RULE, "fallback", conditions, seeds).mean()
        results[name] = {"stats": stats, "fallback": float(rate)}
    if not results["strips"]["fallback"] > 0:
        raise ValueError("No fallback exercised")
    return results


def proof(folder):
    if base.verify(HERE / "fusion-results") != "sharp":
        raise ValueError("Expected frozen sharp")
    path = folder / "comparison.csv"
    return {
        "method": RULE,
        "code": sources(),
        "table": sha256_file(path),
        **verify_rows(base.read(path)),
    }


def verify(folder):
    data = proof(folder)
    if data != json.loads((folder / "comparison.json").read_bytes()):
        raise ValueError("Changed consensus recipe or results")
    return data["method"]


def run(cache, folder):
    code = sources()
    folder.mkdir(mode=0o700)
    with (
        (folder / "comparison.csv").open("x") as stream,
        ProcessPoolExecutor(max_workers=4) as pool,
    ):
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(("seed", "case", "method", *KEYS))
        for part in pool.map(evaluate, [(cache, s) for s in (*FRESH, *base.TEST)]):
            writer.writerows(part)
            stream.flush()
            print("Scored", part[0][0], flush=True)
    if code != sources():
        raise ValueError("Changed source")
    data = proof(folder)
    (folder / "comparison.json").write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
    print("Verified", verify(folder))


if __name__ == "__main__":
    run(Path(sys.argv[1]), Path(sys.argv[2]))
