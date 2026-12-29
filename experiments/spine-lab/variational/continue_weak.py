"""Fit the selected weak-transition rule only on a verified mixed parent."""

import argparse
import os
from pathlib import Path

import compare_weak as experiment
import numpy as np
import reconstruct as assembly
import validate_mixed
from assess import frozen, private_output
from compare_gray import HERE
from conditional import path_margins
from continue_branches import lineage
from continue_gray import check_total
from elastic import Slab
from inputs import FIT, document, read_inputs, registered, sealed
from mixed_noise import adaptive
from reference import copy_checked, put, save
from weak_surface import CAP, Weak

from trasluz.core.hashing import sha256_file, write_sidecar


def ancestry(manifest, base, first, guarded, rank, parent):
    middle, _, refs = lineage(manifest, base, first, guarded, rank)
    data, table, (_, before) = frozen(manifest, base, parent)
    proof = document(parent / "checked.json")
    if (
        data["method"] != "mixed"
        or data["parent"] != sealed(rank / "checked.json")
        or data["files"]["before.npz"] != middle["files"]["after.npz"]
        or data["files"]["before.glb"] != middle["files"]["model.glb"]
        or not proof["checks"]["passed"]
        or not proof["blender_reopened"]
        or proof["source"] != data["inputs"]["source"]
        or proof["inputs"]["frozen.json"] != sealed(parent / "frozen.json")
        or any(proof["inputs"][k] != v for k, v in data["files"].items())
        or any(Path(k).name != k or sealed(parent / k) != v for k, v in proof["inputs"].items())
        or any(data["code"][k] != v for k, v in validate_mixed.sources().items())
    ):
        raise ValueError("Unverified mixed parent")
    for k in before:
        check_total(refs[0][k], before[k])
    return data, table, (*refs, before)


def build(manifest, volumes, base, first, guarded, rank, parent, experiment_dir, out):
    private_output(out)
    method = experiment.verify(experiment_dir)
    cap = 0.12 if method == "short" else CAP
    code = {
        **experiment.sources(),
        **{
            name: sha256_file(HERE / name)
            for name in (
                "inputs.py",
                "reconstruct.py",
                "continue_gray.py",
                "continue_conditional.py",
                "continue_branches.py",
                "continue_weak.py",
            )
        },
    }
    data, table, models = ancestry(manifest, base, first, guarded, rank, parent)
    before = models[-1]
    proof = sealed(parent / "checked.json")
    labels, _, inputs = read_inputs(manifest, base)
    raw, local = registered(manifest, volumes, FIT)
    hashes = {k: sealed(volumes / (k + ".nii.gz")) for k in raw}
    expected = document(parent / "scene-inputs.json")["sources"]
    if len(set(hashes.values())) != len(FIT) or hashes != {k: expected[k] for k in FIT}:
        raise ValueError("Unmatched fit acquisitions")
    slabs = [Slab.prepare(image, t) for image, t in local.values()]
    views = [adaptive(v) for v in slabs]
    clipped = {k: d["clipped"] for k, d in data["decisions"].items()}
    decisions, fields, after = {}, {}, {}
    out.mkdir(mode=0o700)
    print("Verified parent", flush=True)
    with np.load(parent / "fields.npz", allow_pickle=False) as old:
        for item in table.structures:
            k = item.key
            mesh = before[k]
            references = tuple(m[k] for m in models)
            other = [m for name, m in before.items() if name != k]
            protected = old[k + "__protected"] | assembly.locks(mesh, other, labels, item.label)
            excluded = old[k + "__allowed"] | old[k + "__dual"].any(0)
            state = Weak(references, views, protected, excluded)
            edit = state.edit(method)
            if (edit.allowed & state.blocked).any() or np.any(edit.step[~edit.allowed]):
                raise ValueError("Invalid weak transition edit")
            candidate, verdict = assembly.select(mesh, edit.step, edit.allowed, labels, item)
            delta = candidate.points - mesh.points
            margin = path_margins(references, mesh, delta)
            if (
                check_total(mesh, candidate) > cap + 1e-4
                or np.any(delta[~edit.allowed])
                or not np.all(margin >= 0.6)
            ):
                raise ValueError("Failed exported weak transition check")
            after[k] = candidate
            decisions[k] = dict(
                clipped=clipped[k],
                total_peak=check_total(references[0], candidate),
                path_margin=float(margin.min()),
                **verdict,
            )
            fields[k + "__votes"] = np.stack(
                [(v.vote.shift, v.vote.weight) for v in edit.estimates]
            )
            fields[k + "__polarity"] = np.stack([v.polarity for v in edit.estimates])
            fields[k + "__spread"] = np.stack([v.spread for v in edit.estimates])
            fields[k + "__sensitivity"] = np.stack([v.sensitivity for v in edit.estimates])
            fields[k + "__uncertainty"] = edit.spread
            fields[k + "__protected"] = state.blocked
            fields[k + "__excluded"] = excluded
            fields[k + "__allowed"] = edit.allowed
            fields[k + "__adjacent"] = edit.adjacent
            fields[k + "__shell"] = fields[k + "__trim"] = edit.step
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
        or method != experiment.verify(experiment_dir)
        or any(sha256_file(HERE / k) != v for k, v in code.items())
    ):
        raise ValueError("Stale inputs")
    put(
        out / "frozen.json",
        {
            "inputs": inputs,
            "code": code,
            "files": files,
            "guard": data["guard"],
            "parent": proof,
            "method": method,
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
        "parent",
        "experiment_dir",
        "out",
    ):
        parser.add_argument(name, type=Path)
    build(**vars(parser.parse_args()))
