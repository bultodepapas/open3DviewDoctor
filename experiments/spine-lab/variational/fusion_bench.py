"""Compare estimates of missing data on untouched stacks and erased centres."""

import json
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import cross_phantom
import cross_read
import fusion_sites
import fusion_volume
import numpy as np
import weave_trial
from compare_gray import HERE

from trasluz.core.hashing import sha256_file

VOLUME = tuple(range(9451, 9463))
SITES = tuple(range(9551, 9563))
COUNT = 128
CODE = (
    "fusion_bench.py",
    "fusion_sites.py",
    "fusion_volume.py",
    "weave_trial.py",
    "weave.py",
    "cross_hidden.py",
    "cross_read.py",
    "cross_gp.py",
    "cross_phantom.py",
    "margins.py",
    "margin_reader.py",
    "profile_fit.py",
    "elastic.py",
    "paired_stats.py",
)


def volume(seed):
    rows = []
    for case in weave_trial.CASES:
        rows.extend(weave_trial._evaluate(seed, case))
        primary, other, truth, clean = weave_trial.scene(seed, case)
        k = weave_trial.MIDDLE
        factor = weave_trial.FACTOR
        estimate = fusion_volume.reconstruct(primary, [other], factor=factor)
        pixels = primary.image.data.copy()
        pixels[:, :, k] = np.nan
        erased = replace(primary, image=primary.image.with_data(pixels))
        held = fusion_volume.reconstruct(erased, [other], factor=factor, hidden=(k,))
        if not all(np.allclose(x.affine, truth.affine) for x in (estimate, held)):
            raise ValueError("Shifted reconstruction grid")
        inserted = np.broadcast_to(np.arange(truth.shape[2]) % factor != 0, truth.shape)
        edge = inserted & (np.linalg.norm(np.gradient(truth.data), axis=0) >= 0.12)
        error = np.abs(estimate.fused - truth.data)
        rows.append(
            {
                "seed": seed,
                "case": case,
                "method": "fusion",
                "inserted_mae": float(error[inserted].mean()),
                "edge_mae": float(error[edge].mean()),
                "hidden_mae": float(abs(held.prediction[:, :, k] - clean[:, :, k]).mean()),
            }
        )
    return rows


def estimates(views, points, normals):
    first = views[0]
    if not np.allclose(first.image.patient_to_index(points)[:, 2], 3):
        raise ValueError("Expected common target plane")
    pixels = first.image.data.copy()
    pixels[:, :, 3] = np.nan
    safe = replace(first, image=first.image.with_data(pixels))
    samples = cross_read.observe(
        (safe, *views[1:]), points, normals, np.zeros(len(points)), hide_primary=True
    )
    if samples[:, 0, 1].any():
        raise ValueError("Hidden-plane leakage")
    primary = samples[:, 0, ::2]
    ok = (primary[:, :, 3] > 0).all(1) & (primary[:, 0, 4] == primary[:, 1, 4])
    yield "linear", primary[:, :, 2].mean(1), None, ok
    for key, s in (("cross", samples[:, 1:]), ("kriging", cross_read.screen(samples))):
        mu, sd = cross_read.predict(s)
        valid = ((s[:, :, :, 3] > 0).any(2).sum(1) >= 2) & (sd < 0.36)
        yield key, mu, sd, valid
        if key == "kriging":
            # Fix the earlier acceptance set to expose any loss from deblurring.
            new, scale = fusion_sites.predict(s)
            yield "fusion", new, scale, valid


def sites(seed, n=COUNT):
    rows = []
    for case, views, points, normals, truth in cross_phantom.scenes(seed, n):
        preds = list(estimates(views, points, normals))
        common = np.logical_and.reduce([ok for *_, ok in preds])
        for method, mu, sd, ok in preds:
            err = None if truth is None else np.abs(mu - truth)
            rows.append(
                {
                    "seed": seed,
                    "case": case,
                    "method": method,
                    "accepted": int(ok.sum()),
                    "mae": float(err[ok].mean()) if truth is not None and ok.any() else None,
                    "common": int(common.sum()),
                    "paired_mae": float(err[common].mean())
                    if truth is not None and common.any()
                    else None,
                    "wrong": int((err[ok] > 0.5).sum()) if truth is not None else None,
                    "within": int((err[ok] <= 1.96 * sd[ok]).sum())
                    if truth is not None and sd is not None
                    else None,
                }
            )
    return rows


def sources():
    return {k: sha256_file(HERE / k) for k in CODE}


def receipt(folder):
    return {
        "code": sources(),
        "tables": {k: sha256_file(folder / k) for k in ("volume.json", "sites.json")},
    }


def verify(folder):
    if receipt(folder) != json.loads((folder / "bench.json").read_bytes()):
        raise ValueError("Changed interpolation experiment")
    values = []
    for name, seeds in (("volume", VOLUME), ("sites", SITES)):
        data = json.loads((folder / (name + ".json")).read_bytes())
        if data["seeds"] != list(seeds) or (name == "sites" and data["count"] != COUNT):
            raise ValueError("Different seeds or site count")
        cases = (
            weave_trial.CASES if name == "volume" else (*cross_phantom.SIGNAL, *cross_phantom.NULL)
        )
        methods = (
            (*weave_trial.METHODS, "fusion")
            if name == "volume"
            else ("linear", "cross", "kriging", "fusion")
        )
        expected = {(s, c, m) for s in seeds for c in cases for m in methods}
        rows = data["rows"]
        if (
            len(rows) != len(expected)
            or {(r["seed"], r["case"], r["method"]) for r in rows} != expected
        ):
            raise ValueError("Missing conditions")
        if name == "volume":
            for metric in weave_trial.METRICS:
                error = lambda method, metric=metric, rows=rows: np.mean(
                    [row[metric] for row in rows if row["method"] == method]
                )
                if not 0 <= error("fusion") < error("weave"):
                    raise ValueError("No average improvement over the earlier volume")
        else:
            matched = {(r["seed"], r["case"]): r for r in rows if r["method"] == "kriging"}
            scores = np.zeros(2)
            for r in rows:
                if r["method"] != "fusion":
                    continue
                old = matched[r["seed"], r["case"]]
                if r["accepted"] != old["accepted"] or r["common"] != old["common"]:
                    raise ValueError("Different test sites")
                if r["case"] in cross_phantom.NULL and r["accepted"]:
                    raise ValueError("Prediction on an empty control")
                if r["accepted"]:
                    scores += r["accepted"] * np.array([r["mae"], old["mae"]])
            if not 0 <= scores[0] < scores[1]:
                raise ValueError("No average improvement over kriging")
        values.append(data)
    return tuple(values)


def write(path, data):
    with path.open("x") as stream:
        stream.write(json.dumps(data, indent=2, allow_nan=False) + "\n")


def run(folder):
    folder.mkdir(exist_ok=True)
    stamp = sources()
    with ProcessPoolExecutor(max_workers=2) as pool:
        for name, seeds, func in (("volume", VOLUME, volume), ("sites", SITES, sites)):
            records = [r for part in pool.map(func, seeds) for r in part]
            contents = {"seeds": seeds, "rows": records}
            if name == "sites":
                contents["count"] = COUNT
            write(folder / (name + ".json"), contents)
            print("Scored", name, flush=True)
    if sources() != stamp:
        raise ValueError("Reader changed")
    write(folder / "bench.json", receipt(folder))
    verify(folder)
    print("Verified paired images and sites")


if __name__ == "__main__":
    run(Path(sys.argv[1]))
