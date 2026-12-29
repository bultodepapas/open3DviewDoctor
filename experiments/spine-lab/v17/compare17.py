"""Paired synthetic V17 experiment. No input files, subjects or runtime plugins."""

from __future__ import annotations

import argparse
import csv
import json
import platform
from pathlib import Path

import numpy as np
import scipy
from protocol17 import HIDDEN, LABELS, PLANES, candidate, phantom
from scipy.ndimage import label as components
from vtkmodules.vtkCommonCore import vtkVersion

from trasluz.core.coords import gltf_m_to_lps_mm
from trasluz.core.hashing import sha256_bytes, sha256_file, write_sidecar
from trasluz.core.recipe import Recipe
from trasluz.core.structures import State, Structure, StructureTable, Tier
from trasluz.core.volume import Volume
from trasluz.export.glb import GlbStructure, read_glb, write_glb
from trasluz.mesh import DisplayParameters, build_meshes
from trasluz.mesh.voxelise import revoxelise
from trasluz.verify.roundtrip import check_roundtrips

HERE = Path(__file__).resolve().parent
DEFINITIONS = HERE.parents[2] / "src/trasluz/app/resources"
SEEDS = (101, 202, 303, 404, 505, 606)
SCENARIOS = {
    "clean": {},
    "damage": {"damaged": True},
    "weak": {"damaged": True, "weak": True},
    "shift1": {"damaged": True, "shift": 1},
    "shift3": {"damaged": True, "shift": 3},
    "absent": {"damaged": True, "missing": True},
    "local_warp": {"warp": True},
}
ARMS = ("base", "i", "j", "k")
TABLE = StructureTable(
    structures=[
        Structure(
            label=n,
            key=f"phantom_{n}",
            clinical_name=f"Synthetic {n}",
            name_en=f"Phantom {n}",
            name_es=f"Fantoma {n}",
            model="Synthetic V17",
            colour=(235, 161, 78) if n == 2 else (151, 203, 219),
        )
        for n in LABELS
    ]
)


def errors(labels, truth):
    """Count errors away from BOTH sets of sample planes, even with no cross view."""
    wrong = labels != truth
    # Exploratory breakdown around the local corruption, added after the first run.
    tile = np.s_[23:27, 20:35, :]
    return {
        "hidden": int(wrong[HIDDEN].sum()),
        "tile_hidden": int(wrong[tile][HIDDEN[tile]].sum()),
        "all": int(wrong.sum()),
        "native": int(wrong[PLANES].sum()),
        **{f"part_{v}": int(((labels == v) ^ (truth == v))[HIDDEN].sum()) for v in LABELS},
    }


def geometry(labels, truth):
    """Check the actual standard display mesh against its input before testing it on truth."""
    grid = Volume(labels, np.eye(4))
    models = build_meshes(grid, TABLE, DisplayParameters()).meshes
    by_key = {s.key: (models[s.key].display, s.label) for s in TABLE.structures}
    checks = check_roundtrips(by_key, grid)
    failures = [
        f"{key}/{g.check}"
        for key, result in checks.items()
        for g in result.gates
        if g.stops_pipeline
    ]
    occupied = np.zeros_like(labels)
    overlap = 0
    for mesh, n in by_key.values():
        mask = revoxelise(mesh, grid)
        overlap += int(np.count_nonzero(mask & (occupied != 0)))
        occupied[mask] = n
        if components(mask)[1] != components(truth == n)[1]:
            failures.append(f"phantom_{n}/components")
    if overlap:
        failures.append("voxel_overlap")
    if failures:
        return None, {"failed": failures, "overlap": overlap}
    return by_key, {"failed": [], "overlap": overlap, "mesh": errors(occupied, truth)}


def studio_job(folder, meshes, image, code, recipe_id):
    """Write synthetic, tier D geometry and three registered intensity cards for the trusted exporter."""
    folder.mkdir()
    items = [GlbStructure(s, meshes[s.key][0], Tier.D, State.CARE) for s in TABLE.structures]
    glb = folder / "model.glb"
    write_glb(items, glb, asset_extras={"synthetic": True, "arm": code, "recipe_id": recipe_id})
    nodes, _ = read_glb(glb)
    if set(nodes) != set(meshes):
        raise ValueError("GLB lost a part")
    for key, node in nodes.items():
        original = meshes[key][0]
        if not np.array_equal(node.triangles, original.triangles) or not np.allclose(
            gltf_m_to_lps_mm(node.points), original.points, atol=1e-5, rtol=0
        ):
            raise ValueError("GLB changed geometry")
    write_sidecar(glb)
    cards = []
    for index, plane in enumerate((4, 5, 6)):
        pixels = np.clip(image[plane].T / 180, 0, 1)
        np.save(folder / f"card{index}.npy", pixels, allow_pickle=False)
        x = 2 + plane * 5
        h, w = pixels.shape
        corners = [[x, -0.5, -0.5], [x, w - 0.5, -0.5], [x, w - 0.5, h - 0.5], [x, -0.5, h - 0.5]]
        cards.append((np.array(corners) / 1000).tolist())
    # Keep the camera and materials matched across branches, independently of portable presets.
    plan = {
        "layout": "parts",
        "material": "atlas",
        "frame_percent": 122,
        "slices": 3,
        "views": ["anterior", "left", "superior"],
        "looks": [],
    }
    spec = {
        "studio": plan,
        "cards": cards,
        "projection": False,
        "slice_only": False,
        "notice": [
            "Synthetic phantom only. Experimental illustration.",
            "Solo fantoma sintético. Ilustración experimental.",
        ],
    }
    (folder / "plan.json").write_text(json.dumps(spec, allow_nan=False) + "\n")


def evaluate(folder):
    folder.mkdir(parents=True, exist_ok=False)
    ids = {
        code: Recipe.model_validate_json((DEFINITIONS / f"v17{code}.json").read_text()).id
        for code in ARMS[1:]
    }
    provenance = {
        "seeds": SEEDS,
        "scenarios": SCENARIOS,
        "recipe_ids": ids,
        "python": platform.python_version(),
        "machine": platform.machine(),
        "numpy": np.__version__,
        "scipy": scipy.__version__,
        "vtk": vtkVersion.GetVTKVersion(),
        "sources": {
            f.name: sha256_file(f)
            for f in sorted(HERE.glob("*.py"))
            if not f.name.startswith("test")
        },
    }
    (folder / "manifest.json").write_text(json.dumps(provenance, indent=2) + "\n")
    rows = []
    for seed in SEEDS:
        # Shared arrays are identical under several controls. Cache only within one truth.
        cache = {}
        for scenario, kwargs in SCENARIOS.items():
            case = phantom(seed, **kwargs)
            for arm in ARMS:
                labels, notes = (case.baseline, {}) if arm == "base" else candidate(arm, case)
                digest = sha256_bytes(labels.tobytes())
                demo = seed == SEEDS[0] and scenario == "damage"
                if digest not in cache or demo:
                    meshes, record = geometry(labels, case.truth)
                    cache[digest] = record
                    if demo and meshes:
                        studio_job(folder / arm, meshes, case.image, arm, ids.get(arm))
                result = cache[digest]
                row = dict(
                    seed=seed,
                    scenario=scenario,
                    arm=arm,
                    sha256=digest,
                    changed=int((labels != case.baseline).sum()),
                    native_changed=int((labels[PLANES] != case.primary).sum()),
                    **errors(labels, case.truth),
                    **result,
                    decision=notes,
                )
                rows.append(row)
        print("Scored", seed, flush=True)
    (folder / "results.json").write_text(json.dumps(rows, indent=2, allow_nan=False) + "\n")
    write_summary(folder / "summary.csv", rows)


def write_summary(path, rows):
    with path.open("x", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(
            [
                "scenario",
                "arm",
                "n",
                "edits",
                "hidden",
                "native",
                "all",
                "failed_mesh",
                "mesh_hidden",
                "mesh_tile_hidden",
                "mesh_wins",
                "mesh_ties",
                "mesh_losses",
            ]
        )
        for scenario in SCENARIOS:
            group = [r for r in rows if r["scenario"] == scenario]
            base = {r["seed"]: r for r in group if r["arm"] == "base"}
            for arm in ARMS:
                cases = [r for r in group if r["arm"] == arm]
                valid = [r for r in cases if not r["failed"] and not base[r["seed"]]["failed"]]
                diffs = [r["mesh"]["hidden"] - base[r["seed"]]["mesh"]["hidden"] for r in valid]
                writer.writerow(
                    [
                        scenario,
                        arm,
                        len(cases),
                        sum(r["changed"] > 0 for r in cases),
                        *(sum(r[k] for r in cases) for k in ("hidden", "native", "all")),
                        sum(bool(r["failed"]) for r in cases),
                        sum(r["mesh"]["hidden"] for r in valid) if len(valid) == len(cases) else "",
                        sum(r["mesh"]["tile_hidden"] for r in valid)
                        if len(valid) == len(cases)
                        else "",
                        sum(d < 0 for d in diffs),
                        diffs.count(0),
                        sum(d > 0 for d in diffs),
                    ]
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="Fresh ignored output directory")
    evaluate(parser.parse_args().folder)
