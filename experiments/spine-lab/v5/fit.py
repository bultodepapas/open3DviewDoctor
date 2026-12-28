"""Compare disc-only observations with and without a cross-orientation veto."""

import json
import sys
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

from trasluz.core.hashing import sha256_file, verify_sidecar, write_sidecar
from trasluz.core.volume import load_nifti

lab = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(lab), str(lab / "v4")]
from refine import constraints, fit_views
from round3_fit import clone, deform, dump, geometry
from surface import group, read, save

RECIPE = {"grid": 2.8, "spring": 0.16, "tether": 0.13, "limit": 0.22}


def check_reference(prior, out):
    verify_sidecar(prior / "crossings.json")
    verify_sidecar(out / "pose.json")
    if (
        json.loads((prior / "crossings.json").read_text())["registration_sha256"]
        != json.loads((out / "pose.json").read_text())["registration_sha256"]
    ):
        raise ValueError("V4/V5 inputs differ")


def stage(prior, out):
    check_reference(prior, out)
    for src, dest in [
        ("previous.npz", "reference.npz"),
        ("final.npz", "previous.npz"),
        ("combined.npz", "layers4.npz"),
        ("desk.blend", "desk.blend"),
        ("acquisition.json", "acquisition.json"),
    ]:
        clone(prior / src, out / dest)
    # Retain only the display preference, not new model instructions.
    old = json.loads((prior / "finish.json").read_text())
    dump(
        out / "finish.json",
        {"provider": "inherited", "arguments": {"view": old["arguments"]["view"]}},
    )


def gather(model, views, slabs):
    """One row per segment with support in the projected and observed profile."""
    rows = []
    labels = []
    sources = []
    stats = {}
    for view in views:
        name = view[0]
        try:
            r, s = constraints(model, [view], slabs, "box")
        except ValueError as e:
            if str(e) == "No reliable profiles":
                continue
            raise
        stats.update(s)
        for key, record in s[name].items():
            labels.extend([key] * record["used"])
        rows.append(r)
        sources.extend(["axial" if name.startswith("fit") else name] * len(r))
    if not rows:
        raise ValueError("No profiles")
    return np.vstack(rows), np.array(labels), np.array(sources), stats


def reconcile(r, labels, source):
    """Leave each orientation out of its own neighbourhood. Never bridge discs."""
    pos, normal, d, w = r[:, :3], r[:, 3:6], r[:, 6], r[:, 7]
    vote = np.zeros(len(r))
    weight = np.zeros(len(r))
    for label in np.unique(labels):
        ids = np.flatnonzero(labels == label)
        a, b = ids[cKDTree(pos[ids]).query_pairs(2.65, output_type="ndarray")].T
        ok = (source[a] != source[b]) & ((normal[a] * normal[b]).sum(1) > 0.75)
        a, b = a[ok], b[ok]
        scale = np.exp(-0.5 * np.sum((pos[a] - pos[b]) ** 2, axis=1) / 1.55**2)
        for i, j in ((a, b), (b, a)):
            q = scale * w[j]
            np.add.at(weight, i, q)
            np.add.at(vote, i, q * d[j])
    valid = weight > 0.035
    predicted = vote / np.maximum(weight, 1e-12)
    opposite = (d * predicted < 0) & (abs(d - predicted) > 0.20)
    veto = valid & (opposite | (abs(d - predicted) > 0.48))
    agree = valid & ~veto & (d * predicted > 0) & (abs(d - predicted) < 0.28)
    return np.select([veto, agree], [-1, 1], 0), predicted, weight


def alternatives(r, labels, source, motion=None):
    state, predicted, weight = reconcile(r, labels, source)
    votes = r.copy()
    votes[:, 7] *= np.select([state < 0, state > 0], [0, 2.1], 0.28)
    use = state > 0
    votes[use, 6] = 0.65 * r[use, 6] + 0.35 * predicted[use]
    strict = votes.copy()
    strict[~use, 7] = 0
    options = {"continue": r, "consensus": votes, "strict": strict}
    if motion is not None:
        retreat = votes.copy()
        retreat[state < 0, 6] = -motion[state < 0] * 0.6
        retreat[state < 0, 7] = r[state < 0, 7] * 1.75
        options["retreat"] = retreat
    return options, state, weight


def history(r, labels, model, before):
    d = np.zeros(len(r))
    for k in np.unique(labels):
        now = model[k]
        if not np.array_equal(now.triangles, before[k].triangles):
            raise ValueError("Topology changed")
        use = labels == k
        ix = cKDTree(now.points).query(r[use, :3])[1]
        d[use] = ((now.points[ix] - before[k].points[ix]) * r[use, 3:6]).sum(1)
    return d


def generate(base, axial, out):
    for item in ["previous.npz", "reference.npz", "pose.json", "acquisition.json"]:
        verify_sidecar(out / item)
    pose = json.loads((out / "pose.json").read_text())
    for k, p in [("base", base), ("axial_fit", axial)]:
        if pose["registration_sha256"][k] != sha256_file(p / "registration.json"):
            raise ValueError("Pose audit changed")
    views = list(fit_views(base, axial))
    slabs = json.loads((out / "acquisition.json").read_text())
    before = read(out / "reference.npz")
    model = read(out / "previous.npz")
    discs = {k: m for k, m in model.items() if group(k) == "discs"}
    r, labels, src, stats = gather(discs, views, slabs)
    options, state, weight = alternatives(r, labels, src, history(r, labels, model, before))
    audit = {
        k: {
            tag: int(np.sum((labels == k) & test))
            for tag, test in {
                "samples": np.ones_like(state, bool),
                "corroborated": state == 1,
                "veto": state < 0,
                "weak_or_single": state == 0,
                "no_neighbours": weight <= 0.035,
            }.items()
        }
        for k in discs
    }
    dump(out / "votes.json", {"pieces": audit, "observations": stats})
    np.savez_compressed(out / "profiles.npz", rows=r, labels=labels, source=src, state=state)
    write_sidecar(out / "profiles.npz")
    for name, image, m in views:
        entry = pose["series"][name]
        if name != "source" and entry["recommended"]:
            updated = [
                (k, img, np.array(entry["candidate_matrix"]) if k == name else mat)
                for k, img, mat in views
            ]
            data = gather(discs, updated, slabs)
            options["pose_" + name] = alternatives(*data[:3])[0]["consensus"]
    for method, rows in options.items():
        new, _ = deform(model, rows[rows[:, 7] > 0], RECIPE, mode="strict")
        info = geometry(model, new)
        if not info["passed"] or info["max_mm"] > RECIPE["limit"] + 0.0001:
            raise ValueError("Motion guard")
        save(out / (method + ".npz"), new, views[0][1])
        print(method, info, flush=True)
    dump(out / "candidates.json", list(options))


def combine(base, out):
    verify_sidecar(out / "final.npz")
    verify_sidecar(out / "layers4.npz")
    verify_sidecar(out / "previous.npz")
    data = read(out / "layers4.npz")
    new = read(out / "final.npz")
    for key, prev in read(out / "previous.npz").items():
        if (
            key not in new
            or not np.array_equal(prev.points, data[key].points)
            or not np.array_equal(prev.triangles, data[key].triangles)
        ):
            raise ValueError("Unexpected V4 reference")
    save(out / "combined.npz", {**data, **new}, load_nifti(base / "source.nii.gz"))


if __name__ == "__main__":
    {"stage": stage, "fit": generate, "combine": combine}[sys.argv[1]](*map(Path, sys.argv[2:]))
