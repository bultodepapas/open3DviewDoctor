"""Condition the bounded local update on bracketing and intersecting native planes."""

import argparse
import os
from pathlib import Path

import companion
import compare_cross as trial
import compare_twin
import cross
import margins
import numpy as np
import reconstruct as assembly
import twin
from assess import frozen, private_output
from compare_gray import HERE
from conditional import path_margins
from continue_gray import check_total
from continue_twin import checked_parent as companion_parent
from elastic import Slab
from inputs import FIT, document, read_inputs, registered, sealed
from mixed_noise import adaptive
from reference import copy_checked, put, save

from trasluz.core.hashing import sha256_file, write_sidecar


def checked_parent(
    manifest, base, first, guarded, rank, mixed, joint, patch, margin, companion_dir, parent
):
    previous, _, models = companion_parent(
        manifest, base, first, guarded, rank, mixed, joint, patch, margin, companion_dir
    )
    data, table, (_, before) = frozen(manifest, base, parent)
    proof = document(parent / "checked.json")
    if (
        data["method"] != "twin"
        or data["rule"] != "detail"
        or data["choice"] != sha256_file(HERE / "twin-results/development.json")
        or data["validation"] != sha256_file(HERE / "twin-results/validation.json")
        or data["rule"] != compare_twin.verify(HERE / "twin-results")
        or data["parent"] != sealed(companion_dir / "checked.json")
        or data["files"]["before.npz"] != previous["files"]["after.npz"]
        or data["files"]["before.glb"] != previous["files"]["model.glb"]
        or not proof["checks"]["passed"]
        or not proof["blender_reopened"]
        or proof["source"] != data["inputs"]["source"]
        or proof["inputs"]["frozen.json"] != sealed(parent / "frozen.json")
        or any(proof["inputs"][k] != v for k, v in data["files"].items())
        or any(Path(k).name != k or sealed(parent / k) != v for k, v in proof["inputs"].items())
        or any(data["code"][k] != v for k, v in compare_twin.sources().items())
        or any(Path(k).name != k or sha256_file(HERE / k) != v for k, v in data["code"].items())
        or document(parent / "scene-inputs.json")["sources"]
        != document(companion_dir / "scene-inputs.json")["sources"]
    ):
        raise ValueError("Unverified twin parent")
    for k in before:
        check_total(models[0][k], before[k])
    return data, table, (*models, before)


def build(
    manifest,
    volumes,
    base,
    first,
    guarded,
    rank,
    mixed,
    joint,
    patch,
    margin,
    companion_dir,
    parent,
    experiment_dir,
    out,
):
    private_output(out)
    rule = trial.verify(experiment_dir)
    data, table, models = checked_parent(
        manifest, base, first, guarded, rank, mixed, joint, patch, margin, companion_dir, parent
    )
    before = models[-1]
    proof = sealed(parent / "checked.json")
    code = {**data["code"], **trial.sources(), "continue_cross.py": sha256_file(Path(__file__))}
    labels, _, inputs = read_inputs(manifest, base)
    raw, local = registered(manifest, volumes, FIT)
    sources = {k: sealed(volumes / (k + ".nii.gz")) for k in raw}
    expected = document(parent / "scene-inputs.json")["sources"]
    if (
        len(set(sources.values())) != len(FIT)
        or sources != {k: expected[k] for k in FIT}
        or sources != data["acquisitions"]
        or tuple(local) != tuple(FIT)
    ):
        raise ValueError("Unmatched margin acquisitions")
    views = [adaptive(Slab.prepare(image, t)) for image, t in local.values()]
    clipped = {k: v["clipped"] for k, v in data["decisions"].items()}
    decisions, fields, after = {}, {}, {}
    out.mkdir(mode=0o700)
    print("Verified input acquisitions", flush=True)
    with np.load(parent / "fields.npz", allow_pickle=False) as old:
        for item in table.structures:
            k = item.key
            refs = tuple(m[k] for m in models)
            mesh = before[k]
            other = [m for name, m in before.items() if name != k]
            fixed = old[k + "__protected"] | assembly.locks(mesh, other, labels, item.label)
            profiles, dual, extra = companion.sample(refs, views, fixed)
            test = twin.inspect_sites(refs, views, fixed, profiles, dual, extra)
            prior = twin.edit(refs, profiles, dual, extra, test, "detail", fixed)
            samples, axes = cross.sample(refs, views, prior, fixed)
            info = cross.context(prior, samples, axes)
            edit = cross.edit(refs, prior, info, rule)
            margins.verify(refs, edit, edit.step)
            candidate, verdict = assembly.select(mesh, edit.step, edit.allowed, labels, item)
            delta = candidate.points - mesh.points
            margins.verify(refs, edit, delta, 1e-4)
            margins.verify(refs, prior, delta, 1e-4)
            margin = path_margins(refs, mesh, delta)
            if check_total(mesh, candidate) > margins.CAP + 1e-4 or not np.all(margin >= 0.60):
                raise ValueError("Quantized edit escaped geometry limits")
            after[k] = candidate
            decisions[k] = dict(
                clipped=clipped[k],
                total_peak=check_total(refs[0], candidate),
                path_margin=float(margin.min()),
                **verdict,
            )
            for suffix, value in {
                "votes": np.stack([(v.shift, v.weight) for v in edit.votes]),
                "profiles": profiles,
                "extra": extra,
                "test": test,
                "axes": axes,
                "chart": samples,
                "context": info,
                "dual": dual,
                "protected": fixed,
                "origin": refs[0].points,
                "allowed": edit.allowed,
                "adjacent": edit.adjacent,
                "support": edit.support,
                "lower": edit.lower,
                "upper": edit.upper,
                "shell": edit.step,
                "trim": edit.step,
            }.items():
                fields[k + "__" + suffix] = value
            print("Checked part", flush=True)
    verified = assembly.validate(after)
    with (out / "fields.npz").open("xb") as stream:
        np.savez_compressed(stream, **fields)
    files = {
        "fields.npz": write_sidecar(out / "fields.npz"),
        "before.npz": copy_checked(parent / "after.npz", out / "before.npz"),
        "after.npz": save(out / "after.npz", after),
        "before.glb": copy_checked(parent / "model.glb", out / "before.glb"),
        "model.glb": assembly.glb(out / "model.glb", table, after, clipped, inputs["source"]),
    }
    if (
        files["before.glb"] != data["files"]["model.glb"]
        or files["before.npz"] != data["files"]["after.npz"]
        or proof != sealed(parent / "checked.json")
        or data["files"]["fields.npz"] != sealed(parent / "fields.npz")
        or any(sealed(volumes / (k + ".nii.gz")) != v for k, v in sources.items())
        or rule != trial.verify(experiment_dir)
        or any(sha256_file(HERE / k) != v for k, v in code.items())
    ):
        raise ValueError("Changed source or evidence")
    put(
        out / "frozen.json",
        {
            "inputs": inputs,
            "code": code,
            "files": files,
            "guard": data["guard"],
            "parent": proof,
            "method": "cross",
            "acquisitions": sources,
            "rule": rule,
            "choice": sha256_file(experiment_dir / "development.json"),
            "validation": sha256_file(experiment_dir / "validation.json"),
            "decisions": decisions,
            "finish": 0,
            "starting_contacts": data["final_contacts"],
            "final_contacts": verified,
        },
    )
    print("Frozen and checked", flush=True)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    for name in (
        "manifest",
        "volumes",
        "base",
        "first",
        "guarded",
        "rank",
        "mixed",
        "joint",
        "patch",
        "margin",
        "companion_dir",
        "parent",
        "experiment_dir",
        "out",
    ):
        parser.add_argument(name, type=Path)
    build(**vars(parser.parse_args()))
