"""Bind an additional normal correction to the checked A3 endpoints and evidence."""

import argparse
import os
from pathlib import Path

import compare_conditional as experiment
import guard_gray
import numpy as np
import reconstruct as assembly
from assess import frozen, private_output
from compare_gray import HERE
from conditional import CAP, Conditional, path_margins
from continue_gray import check_total, parent
from elastic import Evidence, Slab, agree, graph
from inputs import FIT, document, read_inputs, registered, sealed
from reference import copy_checked, put, save
from stress_gray import neighbours

from trasluz.core.hashing import sha256_file, write_sidecar


def endpoints(manifest, base, starting, previous):
    initial, _, (origin, first) = parent(manifest, base, starting)
    data, table, (copied, before) = frozen(manifest, base, previous)
    receipt = document(previous / "checked.json")
    if (
        data.get("method") != guard_gray.METHOD
        or data["parent"] != sealed(starting / "checked.json")
        or data["files"]["before.npz"] != initial["files"]["after.npz"]
        or data["files"]["before.glb"] != initial["files"]["model.glb"]
        or not receipt["checks"]["passed"]
        or not receipt["blender_reopened"]
        or receipt["source"] != data["inputs"]["source"]
        or receipt["inputs"]["frozen.json"] != sealed(previous / "frozen.json")
        or any(receipt["inputs"][k] != v for k, v in data["files"].items())
        or any(Path(k).name != k or sealed(previous / k) != v for k, v in receipt["inputs"].items())
        or any(data["code"][k] != v for k, v in guard_gray.sources().items())
    ):
        raise ValueError("Expected an intact A3 copy of the original illustration")
    for k in first:
        if not np.array_equal(copied[k].points, first[k].points):
            raise ValueError("Different initial frame")
        check_total(origin[k], before[k])
    return data, table, (origin, first, before)


def evidence(fields, k, origin):
    raw = fields[k + "__votes"]
    fixed = fields[k + "__protected"]
    if (
        raw.shape != (len(FIT), 2, len(origin.points))
        or not np.isfinite(raw).all()
        or np.any((raw[:, 1] < 0) | (raw[:, 1] > 1))
    ):
        raise ValueError("Invalid parent evidence")
    votes = [Evidence(*v) for v in raw]
    adjacent = neighbours(graph(origin), votes)
    eligible = adjacent & ~fixed & (agree(votes).weight > 0)
    if not np.array_equal(eligible, fields[k + "__allowed"]) or not np.array_equal(
        adjacent, fields[k + "__adjacent"]
    ):
        raise ValueError("Parent evidence changed")
    return votes, fixed, adjacent, eligible


def build(manifest, volumes, base, starting, previous, experiment_dir, out):
    private_output(out)
    method = experiment.verify(experiment_dir)
    code = {
        **experiment.sources(),
        **{
            k: sha256_file(HERE / k)
            for k in ("continue_conditional.py", "continue_gray.py", "inputs.py", "reconstruct.py")
        },
    }
    data, table, (origin, first, before) = endpoints(manifest, base, starting, previous)
    receipt = sealed(previous / "checked.json")
    labels, _, source = read_inputs(manifest, base)
    raw, local = registered(manifest, volumes, FIT)
    hashes = {k: sealed(volumes / (k + ".nii.gz")) for k in raw}
    if len(set(hashes.values())) != len(FIT) or hashes != {
        k: document(previous / "scene-inputs.json")["sources"][k] for k in FIT
    }:
        raise ValueError("Expected the original fit acquisitions")
    prepared = [guard_gray.conservative(Slab.prepare(image, t)) for image, t in local.values()]
    clipped = {k: v["clipped"] for k, v in data["decisions"].items()}
    out.mkdir(mode=0o700)
    after, decisions, fields = {}, {}, {}
    print("Checked A3 parent and method", flush=True)
    with np.load(previous / "fields.npz", allow_pickle=False) as old:
        for item in table.structures:
            k = item.key
            mesh = before[k]
            votes, protected, adjacent, allowed = evidence(old, k, origin[k])
            other = [part for key, part in before.items() if key != k]
            protected |= assembly.locks(mesh, other, labels, item.label)
            allowed &= ~protected
            state = Conditional(origin[k], first[k], mesh, votes, allowed, prepared)
            proposed = state.propose(method)
            if (proposed.allowed & ~allowed).any() or proposed.step[~proposed.allowed].any():
                raise ValueError("Unsupported edit")
            candidate, verdict = assembly.select(
                mesh, proposed.step, proposed.allowed, labels, item
            )
            step = candidate.points - mesh.points
            peak = check_total(mesh, candidate)
            margin = path_margins((origin[k], first[k], mesh), mesh, step)
            if peak > CAP + 1e-4 or not np.all(margin >= 0.6) or np.any(step[~proposed.allowed]):
                raise ValueError("Failed at exported precision")
            verdict["total_peak"] = check_total(origin[k], candidate)
            verdict["path_margin"] = float(margin.min())
            verdict["controls"] = len(proposed.controls)
            verdict["excluded_control"] = int((allowed & ~proposed.allowed).sum())
            after[k] = candidate
            decisions[k] = dict(clipped=clipped[k], **verdict)
            fields[k + "__protected"] = protected
            fields[k + "__adjacent"] = adjacent
            fields[k + "__votes"] = old[k + "__votes"]
            fields[k + "__allowed"] = proposed.allowed
            fields[k + "__shell"] = fields[k + "__trim"] = proposed.step
            fields[k + "__rank"] = proposed.rank
            fields[k + "__controls"] = proposed.controls
            print("Checked part", flush=True)
    verified = assembly.validate(after)
    with (out / "fields.npz").open("xb") as f:
        np.savez_compressed(f, **fields)
    files = {
        "fields.npz": write_sidecar(out / "fields.npz"),
        "before.npz": copy_checked(previous / "after.npz", out / "before.npz"),
        "after.npz": save(out / "after.npz", after),
        "before.glb": copy_checked(previous / "model.glb", out / "before.glb"),
        "model.glb": assembly.glb(out / "model.glb", table, after, clipped, source["source"]),
    }
    if (
        files["before.glb"] != data["files"]["model.glb"]
        or files["before.npz"] != data["files"]["after.npz"]
        or receipt != sealed(previous / "checked.json")
        or any(sha256_file(HERE / k) != v for k, v in code.items())
        or method != experiment.verify(experiment_dir)
    ):
        raise ValueError("Inputs changed during reconstruction")
    put(
        out / "frozen.json",
        {
            "inputs": source,
            "parent": receipt,
            "method": method,
            "choice": sha256_file(experiment_dir / "choice.json"),
            "validation": sha256_file(experiment_dir / "validation.csv"),
            "guard": data["guard"],
            "code": code,
            "decisions": decisions,
            "files": files,
            "finish": 0,
            "starting_contacts": data["final_contacts"],
            "final_contacts": verified,
        },
    )
    print("Frozen and checked", flush=True)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("manifest", "volumes", "base", "starting", "previous", "experiment_dir", "out"):
        parser.add_argument(name, type=Path)
    build(**vars(parser.parse_args()))
