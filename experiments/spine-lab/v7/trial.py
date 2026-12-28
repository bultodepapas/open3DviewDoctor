"""V7 experiment. Compare the app's earlier display, V5 and frozen, bone-only alternatives."""

import json
import sys
from pathlib import Path

import numpy as np

LAB = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(LAB / "v6"), str(LAB), str(LAB / "v4")]
from refine import registered
from round3_fit import clone, geometry
from round3_linecheck import _gradient, _profiles, _sample, _segments
from score import geometry as consistency
from stage6 import verified, write
from stress import POSES, compare, contrasts
from surface import group, read, transform

from trasluz.core.hashing import sha256_file, verify_sidecar, write_sidecar
from trasluz.core.volume import load_nifti
from trasluz.mesh.store import read_vtp
from trasluz.segment.spine import names_of


def save(path, meshes):
    arrays = {}
    for k, m in meshes.items():
        arrays[k + "__v"] = m.points
        arrays[k + "__f"] = m.triangles
    with path.open("xb") as f:
        np.savez_compressed(f, **arrays)
    return write_sidecar(path)


def stage(base, old, out):
    """Bind both historical inputs to a particular archived image frame."""
    out.mkdir(parents=True, exist_ok=True)
    index = verified(old / "manifest.json")
    if index["version"] != 6:
        raise ValueError("Expected the signed-off V6 workbench")
    for name, dest in [
        ("review.blend", "input.blend"),
        ("v5.npz", "v5.npz"),
        ("layered.npz", "layered.npz"),
        ("planes.json", "planes.json"),
    ]:
        if verify_sidecar(old / name) != index["files"][name]:
            raise ValueError("Unexpected V6 artifact")
        clone(old / name, out / dest)
    reg = json.loads((base / "registration.json").read_text())
    pose = verified(old.parent / "round5/pose.json")
    for name, folder in [("base", base), ("axial_fit", base.parent / "axial-fit")]:
        if pose["registration_sha256"][name] != sha256_file(folder / "registration.json"):
            raise ValueError("Stale registration")
    for file, digest in reg["inputs"].items():
        if sha256_file(base / file) != digest:
            raise ValueError("Changed registry input")
    display = {}
    manifest = json.loads((base / "mesh/meshes.json").read_text())
    previous = read(out / "v5.npz")
    for row in manifest["meshes"]:
        key = row["structure"]["key"]
        if key in previous:
            path = base / "mesh/display" / (key + ".vtp")
            if sha256_file(path) != row["display_sha256"]:
                raise ValueError("Changed app surface")
            display[key] = read_vtp(path)
    if set(display) != set(previous):
        raise ValueError("Unmatched structures")
    save(out / "display.npz", display)
    print("Verified application and lab inputs", len(display), flush=True)


def check(base, out):
    fit = verified(out / "fit/fit.json")
    check_fit(base, out, fit)
    original = read(out / "v5.npz")
    tags = ["v5", *fit["tags"]]
    if any(t not in {"contour", "consensus", "residual"} for t in tags[1:]):
        raise ValueError("Unexpected variant")
    for tag in tags[1:]:
        clone(out / "fit" / (tag + ".npz"), out / (tag + ".npz"))
    hashes = {tag: verify_sidecar(out / (tag + ".npz")) for tag in tags}
    write(out / "frozen.json", {"inputs": hashes})
    volume = load_nifti(base / "native.nii.gz")
    report = {}
    for tag in tags:
        model = read(out / (tag + ".npz"))
        if set(model) != set(original) or any(
            not np.array_equal(m.triangles, original[k].triangles)
            or (group(k) != "vertebrae" and not np.array_equal(m.points, original[k].points))
            for k, m in model.items()
        ):
            raise ValueError("Topology or protected structure changed")
        motion = geometry(original, model)
        stats, overlaps = consistency(model, volume)
        ok = (
            not overlaps
            and motion["passed"]
            and motion["max_mm"] <= 0.16001
            and all(s["closed"] and s["positive"] and s["components"] == 1 for s in stats.values())
        )
        report[tag] = {
            "parts": stats,
            "motion": motion,
            "shared_voxels": overlaps,
            "safe": bool(ok),
        }
        print(tag, motion, overlaps, ok, flush=True)
    write(out / "quality.json", {"inputs": hashes, "results": report})


def check_fit(base, out, fit):
    info = fit["info"]
    if (
        info["baseline_sha256"] != verify_sidecar(out / "v5.npz")
        or info["registration_sha256"] != sha256_file(base / "registration.json")
        or info["fitting_views"] != ["source", "cross"]
        or set(fit["tags"]) != {"contour", "consensus", "residual"}
        or any(
            verify_sidecar(out / "fit" / (t + ".npz")) != info["variants"][t]["sha256"]
            for t in fit["tags"]
        )
    ):
        raise ValueError("Stale fit or unexpected inputs")


def measure(models, image, matrix):
    """The V6 matched-plane control with the target family set to vertebrae."""
    cache = {}
    pitch = np.array(image.spacing[:2])
    delta = np.linalg.solve(image.affine[:3, :3], matrix[:3, :3] @ POSES.T).T
    samples = {}
    for tag, model in models.items():
        samples[tag] = {}
        for key, m in model.items():
            if group(key) != "vertebrae":
                continue
            grid = image.patient_to_index(transform(matrix, m.points))
            rows = []
            for shift in delta:
                xyz = grid + shift
                results = {}
                for k in range(
                    max(0, int(np.ceil(xyz[:, 2].min()))),
                    min(image.shape[2], int(np.floor(xyz[:, 2].max())) + 1),
                ):
                    uv, n, w = _sample(*_segments(xyz, m.triangles, k), pitch)
                    if not len(w):
                        continue
                    if k not in cache:
                        cache[k] = _gradient(image.data[:, :, k], pitch)
                    score = _profiles(*cache[k], uv, n, w, pitch)
                    if score[0] > 0:
                        results[k] = score
                rows.append(results)
            samples[tag][key] = rows
    return compare(samples)


def decisions(summary, quality, preflight):
    """Only T1 can nominate one whole recipe. A nomination is a comparison, never a promotion."""
    options = {}
    for tag, row in quality.items():
        if tag == "v5":
            continue
        if not row["safe"] or not preflight[tag]["passed"] or tag not in summary:
            continue
        delta = summary[tag]["delta_vs_v5"]
        options[tag] = 0.5 * (delta["nominal"] + delta["low"])
    if not options:
        raise ValueError("All recipes failed geometry or coverage")
    return max(sorted(options), key=options.get), options


def evaluate(base, out):
    check_fit(base, out, verified(out / "fit/fit.json"))
    frozen = verified(out / "frozen.json")["inputs"]
    checks = verified(out / "preflight.json")
    quality = verified(out / "quality.json")
    if not (frozen == checks["inputs"] == quality["inputs"]) or any(
        verify_sidecar(out / (k + ".npz")) != d for k, d in frozen.items()
    ):
        raise ValueError("Inconsistent geometry")
    for key in ("max_card_mm", "max_vertex_mm"):
        if not 0 <= checks["grid"][key] <= 0.0002:
            raise ValueError("Calibration failed")
    models = {k: read(out / (k + ".npz")) for k in frozen}
    app = read(out / "display.npz")
    hashes = {**frozen, "display": verify_sidecar(out / "display.npz")}

    def score(series, subjects):
        rows = {}
        for name, image, matrix in registered(base, series):
            parts = measure(subjects, image, matrix)
            summary = contrasts(parts)
            rows[name] = {"parts": parts, "summary": summary}
            print(
                name,
                len(parts),
                {
                    k: [round(v["delta_vs_v5"][m] * 100, 3) for m in ("nominal", "low", "high")]
                    for k, v in summary.items()
                },
                flush=True,
            )
        return rows

    dev = score(["t1"], models)
    chosen, ranking = decisions(dev["t1"]["summary"], quality["results"], checks["contacts"])
    write(
        out / "selection.json",
        {
            "inputs": hashes,
            "chosen_for_review": chosen,
            "ranking": ranking,
            "t1": dev["t1"],
            "poses_mm": POSES.tolist(),
        },
    )
    print("Frozen for review", chosen, flush=True)
    clone(out / (chosen + ".npz"), out / "v7.npz")
    registry = json.loads((base / "registration.json").read_text())
    names = [
        "stir",
        *sorted(k for k in registry["series"] if k.startswith("ax") and k[2:].isdigit()),
    ]
    # Use only V5 and V7 for the primary endpoints. Missing regions of a third
    # model must not restrict the planes that decide the paired comparison.
    paired = score(names, {"v5": models["v5"], "v7": models[chosen]})
    needs = {r["key"] for r in verified(out / "planes.json") if r["key"].startswith("ax")} | {
        "stir"
    }
    result = recommend(paired, needs)
    write(
        out / "validation.json",
        {"series": paired, "selection": verify_sidecar(out / "selection.json"), "decision": result},
    )
    common = score(["t1", *names], {"v5": models["v5"], "display": app, "v7": models[chosen]})
    write(
        out / "comparison.json",
        {"series": common, "inputs": hashes, "selection": verify_sidecar(out / "selection.json")},
    )
    print("Decision", result, flush=True)


def recommend(paired, needs):
    if not any(s.startswith("ax") for s in needs) or "stir" not in needs or set(paired) != needs:
        return "hold"
    for record in paired.values():
        view = record["summary"].get("v7")
        if (
            not record["parts"]
            or not view
            or not all(view[k]["low"] > 0 for k in ("delta_vs_v5", "advantage"))
        ):
            return "hold"
    return "review"


def regional(base, out):
    """A geometrical proxy for local statistics, guarded by canal coverage and axis checks."""
    native = load_nifti(base / "native.nii.gz")
    labels = {key: value for value, key in names_of(set(np.unique(native.data))).items()}
    previous = read(out / "v5.npz")
    chosen = read(out / "v7.npz")
    cuts = {}
    regions = {}
    for key, m in chosen.items():
        if group(key) != "vertebrae":
            continue
        own = native.index_to_patient(np.argwhere(native.data == labels[key]))
        canal = native.index_to_patient(np.argwhere(native.data == labels["spinal_canal"]))
        split = partition(own, canal, m.points)
        delta = np.linalg.norm(m.points - previous[key].points, axis=1)
        cuts[key + "__motion"] = delta.astype("<f4")
        groups = {"whole": np.ones(len(delta), bool)}
        if split is not None:
            groups.update(front=split, posterior=~split)
            cuts[key + "__front"] = split.astype("u1")
        regions[key] = {}
        for name, keep in groups.items():
            at = int(np.argmax(np.where(keep, delta, -1)))
            regions[key][name] = {
                "vertex": at,
                "count": int(keep.sum()),
                "max_mm": float(delta[at]),
                "p95_mm": float(np.percentile(delta[keep], 95)),
            }
    path = out / "regions.npz"
    np.savez_compressed(path, **cuts)
    write(
        out / "regions.json",
        {"parts": regions, "fields": write_sidecar(path), "v7": verify_sidecar(out / "v7.npz")},
    )
    print("Regional partitions", sum(len(g) > 1 for g in regions.values()), flush=True)


def partition(own, canal, points):
    """Use a local canal frame. Decline ambiguous partitions. Adapted from the regional worktree."""
    if not len(own):
        return None
    c = canal[(canal[:, 2] >= own[:, 2].min()) & (canal[:, 2] <= own[:, 2].max())]
    if len(c) < 60 or np.ptp(c[:, 2]) < 1:
        return None
    origin = c.mean(0)
    centered = c - origin
    axis = centered[:, 2] @ centered
    axis /= np.linalg.norm(axis)

    def in_plane(v):
        horizontal = v - axis * (axis @ v)
        return horizontal / max(1e-9, np.linalg.norm(horizontal))

    back = in_plane(np.array([0.0, 1.0, 0.0]))
    relative = own - origin
    initial = relative[relative @ back < np.quantile(centered @ back, 0.05)]
    if len(initial) < len(own) * 0.1:
        return None
    direction = in_plane(-initial.mean(0))
    if direction @ back < np.cos(np.deg2rad(25)):
        return None
    threshold = np.quantile(centered @ direction, 0.05)
    halves = relative @ np.cross(direction, axis) > 0
    front = (points - origin) @ direction < threshold
    for test in (halves, relative @ direction < threshold, front):
        if not len(test) or not 0.1 <= np.mean(test) <= 0.9:
            return None
    return front


if __name__ == "__main__":
    action, base, out = sys.argv[1:4]
    base, out = Path(base), Path(out)
    if action == "stage":
        stage(base, Path(sys.argv[4]), out)
    elif action == "check":
        check(base, out)
    elif action == "evaluate":
        evaluate(base, out)
        regional(base, out)
    else:
        raise ValueError("Unknown action")
