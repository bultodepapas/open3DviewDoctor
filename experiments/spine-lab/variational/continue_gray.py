"""Apply the frozen grayscale experiment to a copy of a checked shell reconstruction."""

import argparse
import csv
import json
import os
from pathlib import Path

import guard_gray
import numpy as np
import reconstruct as assembly
from assess import frozen, private_output
from compare_gray import HERE, select
from elastic import BOUND, Slab
from gray_fit import Trial
from inputs import FIT, document, read_inputs, registered, sealed
from reference import copy_checked, put, save

from trasluz.core.hashing import sha256_file, write_sidecar


def choice(experiment):
    """Verify development selection and source hashes without opening any test results."""
    rows = []
    with (experiment / "development.csv").open() as file:
        for r in csv.DictReader(file):
            numeric = {k: float(r[k]) for k in ("mae", "p95", "worse", "moved", "peak")}
            if not all(np.isfinite(v) and v >= 0 for v in numeric.values()):
                raise ValueError("Invalid development score")
            rows.append(dict(r, seed=int(r["seed"]), flips=int(r["flips"]), **numeric))
    decision = json.loads((experiment / "choice.json").read_bytes())
    if select(rows) != decision or decision["chosen"] == "prior":
        raise ValueError("Unverified experiment or no alternative selected")
    return decision


def guarded_choice(guard):
    """Accept one predeclared follow-up only if both synthetic stages passed."""
    code = guard_gray.sources()
    proofs = {}
    for phase, seeds in (("development", guard_gray.SEEDS), ("validation", guard_gray.HOLDOUT)):
        path = guard / (phase + ".csv")
        proof = json.loads((guard / (phase + ".json")).read_bytes())
        if proof != {"method": guard_gray.METHOD, "phase": phase, "code": code}:
            raise ValueError("Changed follow-up code")
        with path.open() as file:
            rows = []
            for r in csv.DictReader(file):
                scores = {
                    k: float(r[k]) for k in ("mae", "p95", "worse", "moved", "peak", "changed")
                }
                if not all(np.isfinite(x) and x >= 0 for x in scores.values()):
                    raise ValueError("Invalid follow-up score")
                rows.append(dict(r, seed=int(r["seed"]), flips=int(r["flips"]), **scores))
        if not guard_gray.accepted(rows, seeds):
            raise ValueError("Failed follow-up controls")
        proofs[phase] = sha256_file(path)
    return proofs


def parent(manifest, base, previous):
    data, table, parts = frozen(manifest, base, previous)
    proof = document(previous / "checked.json")
    if (
        not proof["checks"]["passed"]
        or not proof["blender_reopened"]
        or data.get("parent") is not None
        or data["finish"] != 0.5
        or proof["source"] != data["inputs"]["source"]
        or proof["inputs"]["frozen.json"] != sealed(previous / "frozen.json")
        or any(proof["inputs"][k] != v for k, v in data["files"].items())
        or any(Path(k).name != k or sealed(previous / k) != v for k, v in proof["inputs"].items())
    ):
        raise ValueError("Expected an intact, checked first generation with finish 0.5")
    return data, table, parts


def check_total(origin, candidate):
    peak = np.linalg.norm(candidate.points - origin.points, axis=1).max()
    dot = np.einsum("ij,ij->i", origin.area_vectors(), candidate.area_vectors())
    if not np.isfinite(peak) or peak > BOUND or not np.all(dot > 0):
        raise ValueError("Invalid total change from original")
    return float(peak)


def build(manifest, volumes, base, previous, experiment, out, guard=None):
    private_output(out)
    decision = choice(experiment)
    method = decision["chosen"]
    details = {}
    if guard is not None:
        if method != "A":
            raise ValueError("Guard requires the Bayesian selection")
        details["guard"] = guarded_choice(guard)
        method = guard_gray.METHOD
    code = {
        **decision["code"],
        **(guard_gray.sources() if guard is not None else {}),
        **{
            name: sha256_file(HERE / name)
            for name in ("continue_gray.py", "reconstruct.py", "inputs.py")
        },
    }
    data, table, (origin, before) = parent(manifest, base, previous)
    receipt = sealed(previous / "checked.json")
    labels, _, source = read_inputs(manifest, base)
    raw, local = registered(manifest, volumes, FIT)
    if len({sealed(volumes / (k + ".nii.gz")) for k in raw}) != len(FIT):
        raise ValueError("Incomplete set or repeated acquisition")
    views = [Slab.prepare(image, t) for image, t in local.values()]
    if guard is not None:
        prepared = [guard_gray.conservative(v) for v in views]
    out.mkdir(mode=0o700)
    clipped = {k: v["clipped"] for k, v in data["decisions"].items()}
    decisions, after, fields = {}, {}, {}
    print("Verified parent and frozen choice", flush=True)
    with np.load(previous / "fields.npz", allow_pickle=False) as old:
        for item in table.structures:
            k = item.key
            mesh = before[k]
            neighbours = [m for name, m in before.items() if name != k]
            protected = old[k + "__protected"] | assembly.locks(
                mesh, neighbours, labels, item.label
            )
            if guard is None:
                trial = Trial(origin[k], views, protected)
                motion, allowed, votes = trial.proposal(method, mesh)
            else:
                trial = guard_gray.Guarded(origin[k], prepared, protected)
                motion, allowed, votes = trial.edit(mesh)
                fields[k + "__adjacent"] = trial.adjacent
            candidate, verdict = assembly.select(mesh, motion, allowed, labels, item)
            verdict["total_peak"] = check_total(origin[k], candidate)
            after[k] = candidate
            decisions[k] = dict(clipped=clipped[k], **verdict)
            fields[k + "__protected"] = protected
            fields[k + "__allowed"] = allowed
            fields[k + "__shell"] = fields[k + "__trim"] = motion
            fields[k + "__votes"] = np.stack([(v.shift, v.weight) for v in votes])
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
        receipt != sealed(previous / "checked.json")
        or files["before.npz"] != data["files"]["after.npz"]
        or files["before.glb"] != data["files"]["model.glb"]
        or any(sha256_file(HERE / k) != v for k, v in code.items())
    ):
        raise ValueError("Changed source during fit")
    put(
        out / "frozen.json",
        {
            "parent": receipt,
            "method": method,
            **details,
            "choice": sha256_file(experiment / "choice.json"),
            "inputs": source,
            "code": code,
            "files": files,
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
    for name in ("manifest", "volumes", "base", "previous", "experiment", "out"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--guard", type=Path)
    build(**vars(parser.parse_args()))
