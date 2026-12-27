"""Read-only checks on the frozen geometry, including sensitivity to slice thickness."""

import json
import sys
from pathlib import Path

import numpy as np
from fit import dump, group, read, verify_sidecar, write_sidecar
from forward import project
from refine import registered


def compare_slabs(central, slab):
    """Fraction of coverage missed by treating the whole slab as a centre-plane mask."""
    if not central.shape == slab.shape or not np.isfinite(central + slab).all():
        raise ValueError("Common finite arrays required")
    total = float(np.sum(slab, dtype=float))
    return {
        "mass": total,
        "outside_centre": float(slab[central < 0.5].sum(dtype=float)) / total if total else None,
    }


def run(base, out):
    def load(n):
        return json.loads((out / (n + ".json")).read_text())

    for filename in [
        "final.npz",
        "previous.npz",
        "blender5.npz",
        "acquisition.json",
        "combined.npz",
        "layers4.npz",
        "anatomia.blend",
    ]:
        verify_sidecar(out / filename)
    dev = load("development_full")
    for v in dev.values():
        for key, part in v["planes"]["parts"].items():
            if (
                part["planes_zero_based"]
                != dev["previous"]["planes"]["parts"][key]["planes_zero_based"]
            ):
                raise ValueError("Unmatched planes")
    if load("reopened")["hash"] != verify_sidecar(out / "anatomia.blend"):
        raise ValueError("Unexpected scene")
    old = read(out / "layers4.npz")
    new = read(out / "combined.npz")
    extracted = read(out / "blender5.npz")
    motion = {}
    for k, part in new.items():
        if not np.array_equal(old[k].triangles, part.triangles):
            raise ValueError("Changed connectivity")
        delta = np.linalg.norm(old[k].points - part.points, axis=1)
        if k in extracted:
            if np.max(abs(part.points - extracted[k].points)) > 1.0e-4:
                raise ValueError("Blender mismatch")
        elif delta.max() > 0:
            raise ValueError("Extra layer shifted")
        motion[k] = {
            "maximum": float(delta.max()),
            "mean": float(delta.mean()),
            "p95": float(np.percentile(delta, 95)),
        }
    summary = {}
    repeats = load("repeats")
    for name, info in load("paired").items():
        keys = [k for k in info["parts"] if group(k) == "discs"]
        if not keys:
            continue
        scores = {}
        for tag in ["previous", "final"]:
            scores[tag] = {
                m: float(np.mean([row[k][m] for row in repeats[name][tag] for k in keys]))
                for m in ("on_edge", "displaced")
            }
        summary[name] = {"keys": keys, "scores": scores}
    slabs = {}
    widths = load("acquisition")
    for name, image, matrix in registered(base, [n for n in summary if n.startswith("ax")]):
        for key in summary[name]["keys"]:
            central, thick = [
                project(extracted[key], image, matrix, h, sigma_mm=0)
                for h in [0.0, widths[name]["thickness_mm"]]
            ]
            rows = [compare_slabs(central[:, :, k], thick[:, :, k]) for k in range(image.shape[-1])]
            slabs[name + "_" + key] = {"all": compare_slabs(central, thick), "frames": rows}
    path = out / "audit.json"
    dump(path, {"motion_mm": motion, "discs": summary, "axial_footprints": slabs})
    write_sidecar(path)


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
