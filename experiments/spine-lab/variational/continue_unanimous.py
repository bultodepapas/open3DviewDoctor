"""Run a validated interval correction on the disjoint long-profile support."""

import argparse
import os
from pathlib import Path

import compare_unanimous as trial
import compare_weak
import numpy as np
import reconstruct as assembly
import unanimous
from assess import frozen, private_output
from compare_gray import HERE
from conditional import path_margins
from continue_gray import check_total
from continue_weak import ancestry
from elastic import Evidence
from inputs import document, read_inputs, sealed
from reference import copy_checked, put, save

from trasluz.core.hashing import sha256_file, write_sidecar


def build(manifest, base, first, guarded, rank, mixed, parent, experiment_dir, out):
    private_output(out)
    method = trial.verify(experiment_dir)
    previous, _, models = ancestry(manifest, base, first, guarded, rank, mixed)
    data, table, (before, _) = frozen(manifest, base, parent)
    proof = document(parent / "checked.json")
    receipt = sealed(parent / "checked.json")
    if (
        data["method"] != "stable"
        or data["parent"] != sealed(mixed / "checked.json")
        or data["files"]["before.npz"] != previous["files"]["after.npz"]
        or data["files"]["before.glb"] != previous["files"]["model.glb"]
        or not proof["checks"]["passed"]
        or not proof["blender_reopened"]
        or proof["source"] != data["inputs"]["source"]
        or proof["inputs"]["frozen.json"] != sealed(parent / "frozen.json")
        or any(proof["inputs"][k] != v for k, v in data["files"].items())
        or any(Path(k).name != k or sealed(parent / k) != v for k, v in proof["inputs"].items())
        or any(data["code"][k] != v for k, v in compare_weak.sources().items())
        or any(Path(k).name != k or sha256_file(HERE / k) != v for k, v in data["code"].items())
        or document(parent / "scene-inputs.json")["sources"]
        != document(mixed / "scene-inputs.json")["sources"]
    ):
        raise ValueError("Invalid weak parent or long-profile evidence")
    code = {**data["code"], **trial.sources(), "continue_unanimous.py": sha256_file(Path(__file__))}
    labels, _, inputs = read_inputs(manifest, base)
    clipped = {k: d["clipped"] for k, d in data["decisions"].items()}
    decisions, fields, after = {}, {}, {}
    out.mkdir(mode=0o700)
    print("Verified chain", flush=True)
    with (
        np.load(mixed / "fields.npz", allow_pickle=False) as old,
        np.load(parent / "fields.npz", allow_pickle=False) as last,
    ):
        for item in table.structures:
            k = item.key
            mesh = before[k]
            refs = tuple(m[k] for m in models)
            admitted = old[k + "__allowed"]
            raw = old[k + "__votes"]
            votes = [Evidence(*v) for v in raw]
            if np.any(admitted & last[k + "__allowed"]) or np.any(
                admitted & ~last[k + "__excluded"]
            ):
                raise ValueError("Overlapping evidence")
            fixed = old[k + "__protected"] | assembly.locks(
                mesh, [m for key, m in before.items() if key != k], labels, item.label
            )
            sites = last[k + "__allowed"]
            if np.any(sites & fixed):
                raise ValueError("Locked signal changed")
            edit = unanimous.correct(refs, votes, admitted, fixed)
            use, step = unanimous.combine(refs, edit, sites, last[k + "__shell"])
            allowed = edit.allowed | use
            candidate, verdict = assembly.select(mesh, step, allowed, labels, item)
            delta = candidate.points - mesh.points
            unanimous.verify(refs, np.where(use[:, None], 0, delta), votes, edit.allowed, 1e-4)
            margin = path_margins(refs, mesh, delta)
            if (
                check_total(mesh, candidate) > 0.20 + 1e-4
                or not np.all(margin >= 0.60)
                or delta[~allowed].any()
            ):
                raise ValueError("Invalid quantized endpoint or area path")
            after[k] = candidate
            decisions[k] = dict(
                clipped=clipped[k],
                total_peak=check_total(refs[0], candidate),
                path_margin=float(margin.min()),
                **verdict,
            )
            for suffix, value in {
                "votes": np.where(sites[None, None], last[k + "__votes"], raw),
                "strong": raw,
                "sites": sites,
                "use": use,
                "protected": fixed,
                "admitted": admitted,
                "adjacent": np.where(sites, last[k + "__adjacent"], old[k + "__adjacent"]),
                "allowed": allowed,
                "prior": edit.prior,
                "lower": edit.lower,
                "upper": edit.upper,
                "shell": step,
                "trim": step,
            }.items():
                fields[k + "__" + suffix] = value
            print("Checked part", flush=True)
    verified = assembly.validate(after)
    with (out / "fields.npz").open("xb") as stream:
        np.savez_compressed(stream, **fields)
    files = {
        "fields.npz": write_sidecar(out / "fields.npz"),
        "before.npz": copy_checked(mixed / "after.npz", out / "before.npz"),
        "after.npz": save(out / "after.npz", after),
        "before.glb": copy_checked(mixed / "model.glb", out / "before.glb"),
        "model.glb": assembly.glb(out / "model.glb", table, after, clipped, inputs["source"]),
    }
    if (
        files["before.glb"] != previous["files"]["model.glb"]
        or files["before.npz"] != previous["files"]["after.npz"]
        or receipt != sealed(parent / "checked.json")
        or data["parent"] != sealed(mixed / "checked.json")
        or previous["files"]["fields.npz"] != sealed(mixed / "fields.npz")
        or data["files"]["fields.npz"] != sealed(parent / "fields.npz")
        or method != trial.verify(experiment_dir)
        or any(sha256_file(HERE / k) != v for k, v in code.items())
    ):
        raise ValueError("Changed evidence or proof")
    put(
        out / "frozen.json",
        {
            "inputs": inputs,
            "code": code,
            "files": files,
            "guard": data["guard"],
            "parent": data["parent"],
            "evidence": receipt,
            "method": method,
            "validation": sha256_file(experiment_dir / "validation.json"),
            "decisions": decisions,
            "finish": 0,
            "starting_contacts": previous["final_contacts"],
            "final_contacts": verified,
        },
    )
    print("Frozen and checked", flush=True)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    for name in (
        "manifest",
        "base",
        "first",
        "guarded",
        "rank",
        "mixed",
        "parent",
        "experiment_dir",
        "out",
    ):
        parser.add_argument(name, type=Path)
    build(**vars(parser.parse_args()))
