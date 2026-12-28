"""Paired, multi-plane evaluation of frozen hybrids. The agents cannot call this module."""

import argparse
import os
from pathlib import Path

import numpy as np
from controls import BONES, CODES, KEYS, PRIOR, combine, median, previous_context
from evaluate import bound, overlap, shared
from export16 import reopen
from produce import audit, frame, read, save, world
from session import VISIBLE, inputs

from trasluz.bench.case import View
from trasluz.bench.judge import read_slices
from trasluz.core.hashing import verify_sidecar
from trasluz.core.volume import load_nifti
from trasluz.simulate.section import plane_of

NEW = ("t1", "stir", "cross")
SERIES = {**{k: (k,) for k in NEW}, "sag": ("source",), "ax": ("fit3", "fit4", "fit5")}


def held_out(name, index, n):
    """One-based indices. Exclude even pictures seen by the V15 supplementary reader."""
    delta = index - 1 - n // 2
    if name in ("t1", "stir"):
        return delta != 0
    if name == "cross":
        return delta not in (-2, 2)
    if name == "source":
        return delta not in VISIBLE
    return name in SERIES["ax"]


def restrict(rows, allowed):
    common = shared(
        {code: {k: v for k, v in values.items() if k in allowed} for code, values in rows.items()}
    )
    if not common["common"]:
        raise ValueError("No common sections")
    return {k: v for k, v in common.items() if k != "scores"}


def balanced(groups, keys):
    """First average the paired levels in each acquisition, then the acquisitions."""
    by_level = {
        c: {key: float(np.mean([groups[name]["levels"][c][key] for name in NEW])) for key in KEYS}
        for c in keys
    }
    values = {c: float(np.mean(list(data.values()))) for c, data in by_level.items()}
    omit = {
        k: {
            c: float(np.mean([v for i, v in data.items() if i != k]))
            for c, data in by_level.items()
        }
        for k in KEYS
    }
    return {"means": values, "levels": by_level, "omit_one": omit}


def variants(base, previous, volumes, root):
    lib = previous_context(base, previous)
    aff = frame(base, volumes)
    old = bound(previous, base)
    models = {k: old[k] for k in PRIOR} | reopen(base, previous, root)
    checks = {}
    # Factor controls. A second state of D never receives an extra vote in the median.
    g = read(root / "G/step-final.json")
    h = read(root / "H/step-final.json")
    controls = {
        "Z": median(lib),
        "X": lib["X"],
        "faces": combine("G", dict(g, depths=g["profiles"]), lib),
        "footprints": combine("G", dict(g, profiles=g["depths"]), lib),
        "hard": combine("H", dict(h, weights=[0 if a == "Z" else 1 for a in h["votes"]]), lib),
    }
    for name, doc in controls.items():
        m = world(doc, aff)
        checks[name] = audit(m, set())
        if not checks[name]["passed"]:
            raise ValueError("Invalid control " + name)
        models[name] = m
    return models, checks


def check_frame(registration, card, native):
    # The image column and row must map back to the exact native plane in the judge.
    if list(native.image.shape) != card["size"] or not np.allclose(
        registration @ np.asarray(card["matrix"]), native.to_mm, rtol=0, atol=1e-5
    ):
        raise ValueError("Display and scoring planes differ")


def check_views(base, volumes):
    cards = inputs(base)
    if (
        verify_sidecar(base / "registration.json")
        != read(base / "manifest.json")["files"]["registration.json"]
    ):
        raise ValueError("Changed registration")
    stacks = read(base / "registration.json")["stacks"]
    for name in sorted({k for k, _ in cards}):
        info = stacks[name]
        path = volumes / (name + ".nii.gz")
        if not info["accepted"] or verify_sidecar(path) != info["hash"]:
            raise ValueError("Missing native view")
        volume = load_nifti(path)
        axis = View(name, volume, volume).axis
        n = volume.shape[axis]
        if sorted(i for k, i in cards if k == name) != list(range(1, n + 1)):
            raise ValueError("Missing native plane")
        for i in range(n):
            check_frame(np.asarray(info["matrix"]), cards[name, i + 1], plane_of(volume, axis, i))
    return len(cards)


def score(models, volumes, stacks):
    # Keep per-cell values, count missing sections and compare offsets on the same support.
    scores = {}
    for group, names in SERIES.items():
        rows = {shift: {k: {} for k in models} for shift in ("mid", "low", "high")}
        bodies = {k: {} for k in models}
        for name in names:
            meta = stacks[name]
            path = volumes / (name + ".nii.gz")
            if not meta["accepted"] or verify_sidecar(path) != meta["hash"]:
                raise ValueError("Unbound image")
            image = load_nifti(path)
            v = View(
                name,
                image,
                image.with_data(np.broadcast_to(np.uint8(0), image.shape)),
                meta["seq"],
                meta["thickness"],
            )
            matrix = np.asarray(meta["matrix"])
            if (
                image.shape[v.axis] != meta["planes"]
                or not np.allclose(matrix[:3, :3].T @ matrix[:3, :3], np.eye(3), atol=1e-5)
                or np.linalg.det(matrix[:3, :3]) <= 0
            ):
                raise ValueError("Check registration")
            for code, parts in models.items():
                for k, m in parts.items():
                    is_body = k in BONES
                    if is_body and group == "ax":
                        continue
                    for key, offset in (("mid", 0), ("low", -0.25), ("high", 0.25)):
                        if is_body and offset:
                            continue
                        out = bodies[code] if is_body else rows[key][code]
                        readings = read_slices(
                            v, m, matrix, height=offset * v.thickness / v.interval_mm
                        )
                        for i, entry in readings.items():
                            if held_out(name, i, meta["planes"]):
                                out[f"{k}/{name}/{i}"] = 100 * entry.net
        fixed = set.intersection(*(set(r) for d in rows.values() for r in d.values()))
        scores[group] = {
            **shared(rows["mid"]),
            "depth": {k: restrict(r, fixed) for k, r in rows.items()},
        }
        if group != "ax":
            scores[group]["bodies"] = shared(bodies)
        print(group, len(scores[group]["common"]), len(fixed), flush=True)
    scores["summary"] = balanced(scores, models)
    scores["sensitivity"] = {
        k: balanced({a: scores[a]["depth"][k] for a in NEW}, models) for k in ("low", "mid", "high")
    }
    return scores


def main(base, previous, volumes, root):
    models, checks = variants(base, previous, volumes, root)
    check_views(base, volumes)
    series = read(base / "registration.json")["stacks"]
    results = score(models, volumes, series)
    results["dice"] = overlap(
        {k: m for k, m in models.items() if k not in {"faces", "footprints", "hard", "X"}}, base
    )
    # The full intersection can penalise narrow or unusually broad outlines.
    # Re-pair just two competitors as a sensitivity check on that choice.
    pairs = {}
    for a, b in [("F1", "F"), ("F1", "A"), ("G", "A"), ("H", "A"), ("G", "H"), ("H", "Z")]:
        paired = {k: shared({c: results[k]["scores"][c] for c in (a, b)}) for k in NEW}
        pairs[a + "-" + b] = {
            "means": balanced(paired, [a, b])["means"],
            "counts": {k: len(paired[k]["common"]) for k in NEW},
        }
    results["paired"] = pairs
    results["controls"] = checks
    results["editions"] = {c: verify_sidecar(root / c / "edition.json") for c in CODES}
    results["reference"] = verify_sidecar(base / "manifest.json")
    results["v15"] = verify_sidecar(previous / "scores.json")
    print({k: round(v, 2) for k, v in results["summary"]["means"].items()})
    save(root / "scores.json", results)


if __name__ == "__main__":
    os.umask(0o077)
    p = argparse.ArgumentParser()
    for key in ("base", "previous", "volumes", "root"):
        p.add_argument(key, type=Path)
    args = p.parse_args()
    main(**vars(args))
