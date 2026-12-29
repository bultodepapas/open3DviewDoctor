"""Apply a validated long-profile rule to a sealed conditional mesh."""

import argparse
import os
from pathlib import Path

import compare_branches as experiment
import compare_conditional
import numpy as np
import reconstruct as assembly
import validate_mixed
from assess import frozen, private_output
from branches import CAP, Pass
from compare_gray import HERE
from conditional import path_margins
from continue_conditional import endpoints
from continue_gray import check_total
from elastic import Slab
from guard_gray import conservative
from inputs import FIT, document, read_inputs, registered, sealed
from mixed_noise import adaptive
from reference import copy_checked, put, save

from trasluz.core.hashing import sha256_file, write_sidecar


def lineage(manifest, base, first, guarded, parent):
    middle, _, (origin, initial, prior) = endpoints(manifest, base, first, guarded)
    data, table, (_, before) = frozen(manifest, base, parent)
    proof = document(parent / "checked.json")
    if (
        data["method"] != "rank"
        or data["parent"] != sealed(guarded / "checked.json")
        or data["files"]["before.npz"] != middle["files"]["after.npz"]
        or data["files"]["before.glb"] != middle["files"]["model.glb"]
        or not proof["checks"]["passed"]
        or not proof["blender_reopened"]
        or proof["source"] != data["inputs"]["source"]
        or proof["inputs"]["frozen.json"] != sealed(parent / "frozen.json")
        or any(proof["inputs"][k] != v for k, v in data["files"].items())
        or any(Path(k).name != k or sealed(parent / k) != v for k, v in proof["inputs"].items())
        or any(data["code"][k] != v for k, v in compare_conditional.sources().items())
    ):
        raise ValueError("Unverified rank parent")
    for k in before:
        check_total(origin[k], before[k])
    return data, table, (origin, initial, prior, before)


def build(manifest, volumes, base, first, guarded, parent, experiment_dir, out, mixed=None):
    private_output(out)
    method = experiment.verify(experiment_dir)
    selected = method
    extra = {}
    if mixed is not None:
        if method != "revisit":
            raise ValueError("Mixed differences require the validated revisit policy")
        selected = validate_mixed.verify(mixed)
        extra["mixed_validation"] = sha256_file(mixed / "validation.json")
    code = {
        **experiment.sources(),
        **(validate_mixed.sources() if mixed is not None else {}),
        **{
            name: sha256_file(HERE / name)
            for name in (
                "inputs.py",
                "reconstruct.py",
                "continue_gray.py",
                "continue_conditional.py",
                "continue_branches.py",
            )
        },
    }
    data, table, models = lineage(manifest, base, first, guarded, parent)
    before = models[-1]
    proof = sealed(parent / "checked.json")
    labels, _, inputs = read_inputs(manifest, base)
    raw, local = registered(manifest, volumes, FIT)
    hashes = {k: sealed(volumes / (k + ".nii.gz")) for k in raw}
    expected = document(parent / "scene-inputs.json")["sources"]
    if len(set(hashes.values())) != len(FIT) or hashes != {k: expected[k] for k in FIT}:
        raise ValueError("Unmatched fit acquisitions")
    slabs = [Slab.prepare(image, t) for image, t in local.values()]
    views = [conservative(v)[0] if mixed is None else adaptive(v) for v in slabs]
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
            state = Pass(references, views, protected, old[k + "__allowed"])
            edit = state.edit(method)
            if (edit.permitted & protected).any() or np.any(edit.step[~edit.permitted]):
                raise ValueError("Invalid branch edit")
            candidate, verdict = assembly.select(mesh, edit.step, edit.permitted, labels, item)
            delta = candidate.points - mesh.points
            margin = path_margins(references, mesh, delta)
            if (
                check_total(mesh, candidate) > CAP + 1e-4
                or np.any(delta[~edit.permitted])
                or not np.all(margin >= 0.6)
            ):
                raise ValueError("Failed exported branch check")
            after[k] = candidate
            decisions[k] = dict(
                clipped=clipped[k],
                total_peak=check_total(references[0], candidate),
                path_margin=float(margin.min()),
                controls=len(state.controls),
                additional=int(np.sum(edit.permitted & ~state.old)),
                **verdict,
            )
            fields[k + "__votes"] = np.stack([(v.shift, v.weight) for v in edit.votes])
            fields[k + "__peaks"] = np.stack([(p.left, p.right, p.weight) for p in state.peaks])
            fields[k + "__protected"] = protected
            fields[k + "__allowed"] = edit.permitted
            fields[k + "__adjacent"] = edit.adjacent
            fields[k + "__dual"] = edit.dual
            fields[k + "__old"] = state.old
            fields[k + "__parent"] = state.parent
            fields[k + "__rank"] = edit.rank
            fields[k + "__controls"] = state.controls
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
        or (mixed is not None and selected != validate_mixed.verify(mixed))
        or any(sha256_file(HERE / k) != v for k, v in code.items())
    ):
        raise ValueError("Stale branch inputs")
    put(
        out / "frozen.json",
        {
            "inputs": inputs,
            "code": code,
            "files": files,
            "guard": data["guard"],
            "parent": proof,
            "method": selected,
            **extra,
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
        "parent",
        "experiment_dir",
        "out",
    ):
        parser.add_argument(name, type=Path)
    parser.add_argument("--mixed", type=Path)
    build(**vars(parser.parse_args()))
