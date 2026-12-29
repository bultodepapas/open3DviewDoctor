"""Rebuild verified V20 demonstration meshes, four stage snapshots and offline 3D comparison."""

import argparse
import base64
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from compare20 import HERE, METHODS, predictions, score
from p import passes
from protocol20 import GROUPS, NAMES, challenge
from surfaces20 import surfaces, table_for

from trasluz.core.coords import gltf_m_to_lps_mm
from trasluz.core.hashing import sha256_bytes, sha256_file, verify_sidecar, write_sidecar
from trasluz.core.structures import State, Tier
from trasluz.core.volume import Volume
from trasluz.export.glb import GlbStructure, read_glb, write_glb
from trasluz.mesh import TriangleMesh
from trasluz.mesh.voxelise import revoxelise

TITLES = {
    "p": "Por partes",
    "q": "Trayectos finos",
    "r": "Vistas rivales",
    "s": "Competencia simultánea",
}


def encode(arr, dtype):
    return base64.b64encode(np.asarray(arr, dtype=dtype).tobytes()).decode("ascii")


def cards(folder, image, code):
    corners = []
    for n, z in enumerate((17, 27, 37)):
        pixels = np.clip(image[:, :, z].T / 200, 0, 1)
        np.save(folder / f"card{n}.npy", pixels, allow_pickle=False)
        h, w = pixels.shape
        coords = [[-0.5, -0.5, z], [w - 0.5, -0.5, z], [w - 0.5, h - 0.5, z], [-0.5, h - 0.5, z]]
        corners.append((np.array(coords) / 1000).tolist())
    # Matched studio in all comparison files, irrespective of each app preset.
    spec = {
        "studio": {
            "layout": "groups",
            "material": "atlas",
            "frame_percent": 122,
            "slices": 3,
            "views": ["anterior", "posterior", "superior"],
            "looks": [],
        },
        "cards": corners,
        "projection": False,
        "slice_only": False,
        "notice": [f"Synthetic illustration V20 / {code}", f"Ilustración sintética V20 / {code}"],
    }
    (folder / "plan.json").write_text(json.dumps(spec, allow_nan=False) + "\n")


def export_job(folder, arr, truth, image, code, recipe):
    parts, failed = surfaces(arr, truth)
    if failed:
        raise ValueError(f"{code} did not pass verification: {failed}")
    folder.mkdir()
    table = table_for(arr)
    items = [GlbStructure(s, parts[s.key][0], Tier.D, State.CARE) for s in table.structures]
    path = folder / "model.glb"
    write_glb(items, path, asset_extras={"arm": code, "synthetic": True, "recipe_id": recipe})
    write_sidecar(path)
    meshes = verified_meshes(path, arr, code, recipe)
    cards(folder, image, code)
    return meshes


def verified_meshes(path, arr, code, recipe):
    verify_sidecar(path)
    nodes, extras = read_glb(path)
    table = table_for(arr)
    if set(nodes) != {s.key for s in table.structures} or extras.get("synthetic") is not True:
        raise ValueError("Unexpected structures")
    if extras.get("arm") != code or extras.get("recipe_id") != recipe:
        raise ValueError("Mismatched demonstration")
    meshes = []
    grid = Volume(arr, np.eye(4))
    for s in table.structures:
        node = nodes[s.key]
        xyz = gltf_m_to_lps_mm(node.points).astype("<f4")
        tri = node.triangles.astype("<u4")
        # Validate the same precision and winding used by the offline renderer.
        if not np.array_equal(revoxelise(TriangleMesh(xyz, tri), grid), arr == s.label):
            raise ValueError(f"{s.key} changed in export")
        meshes.append(
            {
                "label": s.label,
                "group": next(i for i, k in enumerate(GROUPS) if s.label in k),
                "color": s.colour,
                "xyz": encode(xyz, "<f4"),
                "tri": encode(tri, "<u4"),
            }
        )
    return meshes


def export(folder):
    meta = json.loads((folder / "manifest.json").read_text())
    for filename, digest in meta["sources"].items():
        if sha256_file(HERE / filename) != digest:
            raise ValueError(f"Source changed since evaluation: {filename}")
    seed = meta["demo"]
    if seed is None:
        raise ValueError("No complete approved set")
    rows = json.loads((folder / "results.json").read_text())
    jobs = {row["arm"]: row for row in rows if row["seed"] == seed and row["scenario"] == "clean"}
    obs, truth = challenge(seed, "clean")
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = predictions(obs, pool)
    data = {"seed": seed, "arms": []}
    for code in METHODS:
        row = jobs[code]
        arr, _ = results[code]
        if row["failed"] or row["sha256"] != sha256_bytes(arr.tobytes()):
            raise ValueError("Could not reproduce the comparison")
        if score(arr, truth)["xor"] != row["xor"]:
            raise ValueError("Part scores changed")
        meshes = export_job(folder / code, arr, truth, obs[2], code, meta["recipe_ids"][code])
        data["arms"].append(
            {
                "id": code,
                "name": TITLES[code],
                "hidden": row["hidden"],
                "errors": [row["xor"][name] for name in NAMES],
                "meshes": meshes,
            }
        )
    stages = []
    for index, (arr, notes) in enumerate(passes(*obs), 1):
        keys = sum(GROUPS[:index], ())
        expected = results["p"][0]
        if not np.array_equal(arr, np.where(np.isin(expected, keys), expected, 0)):
            raise ValueError("A frozen stage was edited")
        name = f"p0{index}" if index < 5 else "p"
        if index < 5:
            ref = np.where(np.isin(truth, keys), truth, 0)
            export_job(folder / name, arr, ref, obs[2], name, meta["recipe_ids"]["p"])
        stages.append(
            {"stage": index, "folder": name, "sha256": sha256_bytes(arr.tobytes()), **notes}
        )
    (folder / "stages.json").write_text(json.dumps(stages, indent=2) + "\n")
    template = (HERE / "viewer20.html").read_text()
    with (folder / "comparacion.html").open("x") as output:
        output.write(template.replace("/*DATA*/", json.dumps(data, allow_nan=False)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    export(parser.parse_args().folder)
