"""Compare untouched native pixel profiles on a shared support, without fitting to the scores."""

import argparse
import os
from pathlib import Path

import numpy as np
from produce import CODES, TRIALS, frame, read, save, world
from session import VISIBLE

from trasluz.bench.case import View
from trasluz.bench.judge import read_slices
from trasluz.core.coords import gltf_m_to_lps_mm
from trasluz.core.hashing import verify_sidecar
from trasluz.core.structures import StructureTable
from trasluz.core.volume import load_nifti
from trasluz.export import read_glb
from trasluz.mesh import TriangleMesh
from trasluz.mesh.voxelise import revoxelise

LEVELS = ["T12_L1", "L1_L2", "L2_L3", "L3_L4", "L4_L5", "L5_S1"]
KEYS = {f"disc_{i}": "intervertebral_disc_" + k for i, k in enumerate(LEVELS, 1)}
BONES = {f"body_{i}": f"vertebrae_L{i}" for i in range(1, len(KEYS))}
RUNS = CODES + "R"


def bound(root, base):
    models = {}
    for code, recipe in zip(CODES, TRIALS, strict=True):
        model = root / code
        verify_sidecar(model / "checked.json")
        checked = read(model / "checked.json")
        if (
            not checked["checks"]["passed"]
            or not checked["blender_reopened"]
            or checked["recipe"] != recipe.id
        ):
            raise ValueError("Unverified result")
        for name, h in checked["inputs"].items():
            if Path(name).name != name or verify_sidecar(model / name) != h:
                raise ValueError("Stale design")
        items, asset = read_glb(model / "model.glb")
        if asset["recipe_id"] != recipe.id or set(items) != set(KEYS) | set(BONES):
            raise ValueError("Check band correspondence")
        models[code] = {
            k: TriangleMesh(gltf_m_to_lps_mm(m.points), m.triangles) for k, m in items.items()
        }
    verify_sidecar(base / "manifest.json")
    manifest = read(base / "manifest.json")
    for f in ["anatomia.glb", "labels.nii.gz", "structures.json", "registration.json"]:
        if verify_sidecar(base / f) != manifest["files"][f]:
            raise ValueError("Reference changed")
    nodes, _ = read_glb(base / "anatomia.glb")
    models["R"] = {
        k: TriangleMesh(gltf_m_to_lps_mm(nodes[v].points), nodes[v].triangles)
        for k, v in (KEYS | BONES).items()
    }
    return models


def shared(rows):
    # Keep exactly the same level/section pairs and weights for all methods.
    include = sorted(set.intersection(*(set(d) for d in rows.values())))
    if not include:
        return {"common": [], "means": {}, "levels": {}}
    levels = sorted({k.split("/")[0] for k in include})
    table = {
        code: {
            level: float(np.mean([r[k] for k in include if k.split("/")[0] == level]))
            for level in levels
        }
        for code, r in rows.items()
    }
    return {
        "common": include,
        "means": {c: float(np.mean(list(t.values()))) for c, t in table.items()},
        "levels": table,
        "coverage": {k: len(row) for k, row in rows.items()},
        "scores": rows,
    }


def evidence(models, volumes, stacks, series, keys, offset=0):
    rows = {c: {} for c in models}
    for name in series:
        info = stacks[name]
        volume = volumes / (name + ".nii.gz")
        if not info["accepted"] or verify_sidecar(volume) != info["hash"]:
            raise ValueError("Missing registration")
        image = load_nifti(volume)
        v = View(
            name,
            image,
            image.with_data(np.broadcast_to(np.uint8(0), image.shape)),
            info["seq"],
            info["thickness"],
        )
        n = image.shape[v.axis]
        height = offset * v.thickness / v.interval_mm
        for c, parts in models.items():
            for k in keys:
                readings = read_slices(v, parts[k], np.asarray(info["matrix"]), height=height)
                for i, row in readings.items():
                    if name == "source" and (i - 1 - n // 2) in VISIBLE:
                        continue
                    rows[c][f"{k}/{name}/{i}"] = row.net * 100
    return shared(rows)


def overlap(models, base):
    vol = load_nifti(base / "labels.nii.gz")
    labels = StructureTable.load(base / "structures.json")
    take = [i for i in range(vol.shape[2]) if i - vol.shape[2] // 2 not in VISIBLE]
    data = {}
    # Crop the grid after verifying that all predicted and reference masks fit.
    for k, ref in KEYS.items():
        mask = vol.data == labels.by_key(ref).label
        pts = np.vstack(
            [np.argwhere(mask), *(vol.patient_to_index(m[k].points) for m in models.values())]
        )
        left, top = np.maximum(0, np.floor(pts.min(0)[:2]).astype(int) - 1)
        right, end = np.ceil(pts.max(0)[:2]).astype(int) + 2
        mat = vol.affine.copy()
        mat[:3, 3] = vol.index_to_patient(np.array([left, top, 0]))
        from trasluz.core.volume import Volume

        grid = Volume(mask[left:right, top:end].astype(np.uint8), mat)
        truth = grid.data[:, :, take].astype(bool)
        for code, parts in models.items():
            check = revoxelise(parts[k], grid)[:, :, take]
            denom = int(truth.sum() + check.sum())
            if not denom:
                raise ValueError("Empty comparison")
            data.setdefault(code, {})[k] = float(2 * np.sum(check & truth) / denom)
    return {"parts": data, "means": {c: float(np.mean(list(v.values()))) for c, v in data.items()}}


def evaluate(base, volumes, root):
    meshes = bound(root, base)
    mat = frame(base, volumes)
    for c in CODES:
        record = read(root / c / "checked.json")
        if not np.allclose(record["affine"], mat) or record["source"] != verify_sidecar(
            volumes / "source.nii.gz"
        ):
            raise ValueError("Wrong study")
    stacks = read(base / "registration.json")["stacks"]

    def test(data, keys, ax=False, offset=0):
        return evidence(
            data, volumes, stacks, ["fit3", "fit4", "fit5"] if ax else ["source"], keys, offset
        )

    designs = {c: m for c, m in meshes.items() if c in CODES}
    passes = {str(i): world(read(root / "D" / f"step-{i + 1}.json"), mat) for i in range(5)}
    passes["5"] = meshes["D"]
    result = {
        "checks": {c: verify_sidecar(root / c / "checked.json") for c in CODES},
        "reference": verify_sidecar(base / "manifest.json"),
        "sag": test(meshes, KEYS),
        "bodies": test(designs, BONES),
        "ax": test(meshes, KEYS, True),
        "ax_minus": test(meshes, KEYS, True, -0.25),
        "ax_plus": test(meshes, KEYS, True, 0.25),
        "dice": overlap(meshes, base),
        "passes": test(passes, KEYS),
        "passes_ax": test(passes, KEYS, True),
    }
    for name, row in result.items():
        if isinstance(row, dict) and "means" in row:
            print(
                name, len(row.get("common", [])), {k: round(v, 4) for k, v in row["means"].items()}
            )
    save(root / "scores.json", result)


if __name__ == "__main__":
    os.umask(0o077)
    ap = argparse.ArgumentParser()
    ap.add_argument("base", type=Path)
    ap.add_argument("volumes", type=Path)
    ap.add_argument("root", type=Path)
    args = ap.parse_args()
    evaluate(args.base, args.volumes, args.root)
