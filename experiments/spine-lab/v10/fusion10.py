"""Create registered, bounded per-piece proposals from the earlier indexed surfaces."""

import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
LAB = HERE.parent
sys.path.insert(0, str(LAB / "v9"))
from fit9 import (
    LIMIT,
    TARGETS,
    constrain,
    edge_weights,
    group,
    guidance,
    parent,
    read,
    rowdot,
    save,
    verified,
    verify_sidecar,
    write,
)
from surface import adjacency

SOURCES = {
    "v1": (1, "final"),
    "v2": (2, "final"),
    "v3": (3, "final"),
    "v4": (4, "final"),
    "v5": (5, "final"),
    "v6": (6, "paired"),
    "v7": (7, "consensus"),
    "v8": (7, "v7"),
    "v9": (9, "hybrid"),
    "fair": (9, "bilateral"),
}
LABELS = {
    "v1": "V1 · Anchored",
    "v2": "V2 · Axial",
    "v3": "V3 · Balanced",
    "v4": "V4 · Reprojection",
    "v5": "V5 · Disc fit",
    "v6": "V6 · Paired",
    "v7": "V7 · Consensus",
    "v8": "V8 · Reference",
    "v9": "V9 · Hybrid",
    "fair": "V9 · Bilateral",
    "median": "V10 · Median",
    "local": "V10 · Local blend",
}


def load_sources(data):
    earlier = parent(data)
    runs = {}
    digests = {}
    early = json.loads((data / "manifest.json").read_text())["sha256"]
    for tag, (index, name) in SOURCES.items():
        folder = data / f"round{index}"
        file = folder / (name + ".npz")
        digest = verify_sidecar(file)
        if index <= 2 and early[f"data/spine-lab/round{index}/final.npz"] != digest:
            raise ValueError("Unrecognized first-stage model")
        if index == 3 and verify_sidecar(data / "round4/baseline.npz") != digest:
            raise ValueError("Unexpected V3 result")
        if index == 4 and (
            verify_sidecar(data / "round6/v4.npz") != digest
            or verified(data / "round6/manifest.json")["files"]["v4.npz"] != digest
        ):
            raise ValueError("V4 reference changed")
        if index >= 5:
            manifest = verified(folder / "manifest.json")
            if manifest.get("files", manifest)[file.name] != digest:
                raise ValueError("Unexpected snapshot")
        runs[tag] = read(file)
        digests[tag] = digest
    nine = data / "round9"
    index = verified(nine / "manifest.json")
    meta = verified(nine / "anchors.json")
    if (
        index["parent"] != verify_sidecar(data / "round8/manifest.json")
        or meta["parent"] != index["parent"]
        or meta["core"] != digests["v8"]
        or index["files"]["anchors.json"] != verify_sidecar(nine / "anchors.json")
        or meta["fields"] != verify_sidecar(nine / "anchors.npz")
        or verified(nine / "selection.json")["frozen"] != digests["v9"]
        or verified(nine / "reopened.json")["inputs"]["baseline"]
        != verify_sidecar(earlier / "combined.npz")
    ):
        raise ValueError("Wrong parent or evidence map")
    return runs, digests


def compatible(ref, m):
    if not np.array_equal(ref.triangles, m.triangles) or ref.points.shape != m.points.shape:
        raise ValueError("Index mismatch")
    delta = m.points - ref.points
    if not np.isfinite(delta).all() or np.linalg.norm(delta, axis=1).max() > 2:
        raise ValueError("Reference frame mismatch")
    return delta


def robust_field(base, offsets, fields):
    """Equal contribution per distinct trajectory. Local disagreement attenuates older trends."""
    unique = []
    for q in offsets.values():
        if not any(np.allclose(q, prior, atol=1.0e-6, rtol=0) for prior in unique):
            unique.append(q)
    stack = np.stack(unique)
    median = np.median(stack, axis=0)
    mad = np.median(abs(stack - median), axis=0)
    n = base.point_normals()
    graph = edge_weights(base, adjacency(base), n, 0.48, 25)
    mass = np.asarray(graph.sum(1)).ravel()

    def diffuse(x):
        return x + 0.5 * (graph @ x - mass * x)

    trend = diffuse(diffuse(median))
    target, weight, _, _ = fields
    quality = 1 / (1 + (mad / 0.08) ** 2)
    # A coherent historic trend has more influence when the image field is weak.
    pull = (0.18 + 0.56 * (1 - weight)) * quality
    pull = np.where((target * trend < 0) & (weight > 0), 0.0, pull)
    merged = (1 - pull) * offsets["v9"] + pull * trend
    local = 0.75 * merged + 0.25 * diffuse(merged)
    return trend, local, len(unique)


def proposals(ref, models, fields):
    normals, mask, _ = guidance(ref, fields)
    offsets = {tag: rowdot(compatible(ref, m), normals) for tag, m in models.items()}
    # Repeated development alternatives from a single generation do not get extra votes.
    trend, local, n = robust_field(ref, {k: v for k, v in offsets.items() if k != "fair"}, fields)
    offsets.update(median=trend, local=local)
    result = {}
    stats = {}
    for tag, shift in offsets.items():
        if tag in ("v9", "fair"):
            # Already guarded by the verified V9 study. Do not taper twice.
            trial, report = constrain(ref, shift, np.ones_like(mask), normals)
            if not np.allclose(trial.points, models[tag].points, atol=1e-8, rtol=0):
                raise ValueError("Unable to replay V9 positions")
            trial = models[tag]
        else:
            trial, report = constrain(ref, shift, mask, normals)
        delta = np.linalg.norm(trial.points - ref.points, axis=1)
        if np.any(delta[mask == 0] > 1e-8) or delta.max() > LIMIT + 1e-8:
            raise ValueError("Protected movement")
        if tag != "v8" and report["moved"] == 0:
            continue
        if any(np.allclose(trial.points, m.points, atol=1.0e-7, rtol=0) for m in result.values()):
            continue
        result[tag] = trial
        stats[tag] = report
    return result, {"distinct_fields": n, "trials": stats}


def stage(data, out):
    sources, digests = load_sources(data)
    fields = np.load(data / "round9/anchors.npz", allow_pickle=False)
    reference = sources["v8"]
    cases = {k: {} for k in LABELS}
    details = {}
    for key, m in reference.items():
        if group(key) not in TARGETS:
            continue
        trials, details[key] = proposals(
            m, {tag: meshes[key] for tag, meshes in sources.items()}, fields[key]
        )
        if "v8" not in trials:
            raise ValueError("Missing baseline")
        for tag, trial in trials.items():
            cases[tag][key] = trial
    models = {
        tag: save(out / ("candidate_" + tag + ".npz"), subset)
        for tag, subset in cases.items()
        if subset
    }
    write(
        out / "pool.json",
        {
            "source_sha256": digests,
            "parent": verify_sidecar(data / "round9/manifest.json"),
            "details": details,
            "candidates": models,
        },
    )
    print("Built", sum(len(m) for m in cases.values()), "indexed alternatives", flush=True)


if __name__ == "__main__":
    stage(Path(sys.argv[1]), Path(sys.argv[2]))
