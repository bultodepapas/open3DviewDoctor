"""Replay a complete experiment and export editable assemblies and ordered pieces."""

import argparse
import base64
import json
from pathlib import Path

import numpy as np
from assemble21 import METHODS, assemble, score
from compare21 import HERE, RESOURCES, VARIANTS, provenance
from protocol21 import GROUPS, SIZE, challenge
from surfaces21 import identity, surfaces, table_for

from trasluz.core.coords import gltf_m_to_lps_mm
from trasluz.core.hashing import sha256_bytes, verify_sidecar, write_sidecar
from trasluz.core.recipe import Recipe
from trasluz.core.structures import State, Tier
from trasluz.core.volume import Volume
from trasluz.export.glb import GlbStructure, read_glb, write_glb
from trasluz.mesh import TriangleMesh
from trasluz.mesh.voxelise import revoxelise

TITLES = {"t": "Por niveles", "u": "Trayectos finos", "v": "Por respaldo visual"}


def encode(a, dtype):
    return base64.b64encode(np.asarray(a, dtype=dtype).tobytes()).decode("ascii")


def cards(folder, image, code, disc=None):
    planes = (27, 47, 67)
    if disc is not None:
        z = planes[disc - 1]
        planes = (z - 3, z, z + 3)
    corners = []
    for n, z in enumerate(planes):
        pixels = np.clip(image[:, :, z].T / 210, 0, 1)
        np.save(folder / f"card{n}.npy", pixels, allow_pickle=False)
        h, w = pixels.shape
        coords = [[-0.5, -0.5, z], [w - 0.5, -0.5, z], [w - 0.5, h - 0.5, z], [-0.5, h - 0.5, z]]
        corners.append((np.array(coords) / 1000).tolist())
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
        "notice": [f"Synthetic illustration V21 / {code}", f"Ilustración sintética V21 / {code}"],
    }
    (folder / "plan.json").write_text(json.dumps(spec, allow_nan=False) + "\n")


def verified_glb(path, items, extras):
    write_glb(items, path, asset_extras=extras)
    write_sidecar(path)
    verify_sidecar(path)
    nodes, metadata = read_glb(path)
    if any(metadata.get(k) != value for k, value in extras.items()) or len(nodes) != len(items):
        raise ValueError("Incorrect export metadata")
    for item in items:
        name = item.structure.key
        node = nodes[name]
        if not np.array_equal(node.triangles, item.mesh.triangles) or not np.allclose(
            gltf_m_to_lps_mm(node.points), item.mesh.points, atol=1e-5, rtol=0
        ):
            raise ValueError(f"Changes to exported part {name}")
    return nodes


def export_arm(folder, obs, truth, row, recipe):
    arm = row["arm"]
    arr, steps = assemble(obs, METHODS[arm])
    if row["failed"] or row["steps"] != steps or row["sha256"] != sha256_bytes(arr.tobytes()):
        raise ValueError("Demo did not reproduce the evaluated steps")
    if score(arr, truth)["part_xor"] != row["part_xor"]:
        raise ValueError("Part scores changed")
    order = [s["key"] for s in steps]
    parts, failed = surfaces(arr, order)
    if failed:
        raise ValueError(f"Invalid surface: {failed}")
    table = table_for(order)
    items = [GlbStructure(s, parts[s.key][0], Tier.D, State.CARE) for s in table.structures]
    folder.mkdir()
    (folder / "pieces").mkdir()
    extras = {"arm": arm, "recipe_id": recipe.id, "synthetic": True}
    nodes = verified_glb(folder / "model.glb", items, extras)
    cards(folder, obs.image, arm)
    meshes = []
    prior = np.zeros_like(arr)
    grid = Volume(arr, np.eye(4))
    checkpoints = {}
    audit = []
    for step, (s, item, entry) in enumerate(zip(table.structures, items, steps, strict=True), 1):
        node = nodes[s.key]
        xyz = gltf_m_to_lps_mm(node.points).astype("<f4")
        tri = node.triangles.astype("<u4")
        mask = revoxelise(TriangleMesh(xyz, tri), grid)
        if not np.array_equal(mask, arr == s.label):
            raise ValueError(f"Reprojection failed for {s.key}")
        prior[mask] = s.label
        if sha256_bytes(prior.tobytes()) != entry["sha256"]:
            raise ValueError("A later step changed a locked piece")
        checkpoints[f"step_{step:02d}"] = prior.copy()
        filename = f"{step:02d}_{s.key}.glb"
        verified_glb(folder / "pieces" / filename, [item], {**extras, "step": step})
        meshes.append(
            {
                "label": s.label,
                "name": identity(s.label)[2],
                "color": s.colour,
                "errors": row["part_xor"][s.label - 1],
                "xyz": encode(xyz, "<f4"),
                "tri": encode(tri, "<u4"),
            }
        )
        audit.append({"step": step, "file": filename, "name": s.key, **entry})
        if s.label in GROUPS[1]:
            disc = GROUPS[1].index(s.label) + 1
            path = folder / f"disc_{disc}"
            path.mkdir()
            verified_glb(path / "model.glb", items[:step], {**extras, "step": step, "disc": disc})
            cards(path, obs.image, f"{arm} / disc {disc}", disc)
    np.savez_compressed(folder / "stages.npz", **checkpoints)
    (folder / "steps.json").write_text(json.dumps(audit, indent=2, allow_nan=False) + "\n")
    (folder / "instructions.en.txt").write_text(
        "\n\n".join(i.en for i in recipe.instructions) + "\n"
    )
    return {
        "id": arm,
        "name": TITLES[arm],
        "hidden": row["hidden"],
        "labels": encode(arr, "u1"),
        "meshes": meshes,
    }


def export(folder):
    meta = json.loads((folder / "manifest.json").read_text())
    frozen = provenance()
    if meta["sources"] != frozen["sources"] or meta["recipe_ids"] != frozen["recipe_ids"]:
        raise ValueError("Inputs changed since the comparison")
    seed = meta["demo"]
    obs, truth = challenge(seed, "clean")
    rows = json.loads((folder / "demo.json").read_text())
    data = {
        "seed": seed,
        "shape": SIZE,
        "image": encode(np.clip(obs.image * 255 / 210, 0, 255), "u1"),
        "arms": [],
    }
    for arm in VARIANTS:
        (row,) = (
            r for r in rows if r["arm"] == arm and r["seed"] == seed and r["scenario"] == "clean"
        )
        recipe = Recipe.model_validate_json((RESOURCES / f"v21{arm}.json").read_bytes())
        data["arms"].append(export_arm(folder / arm, obs, truth, row, recipe))
        print("Verified", arm, flush=True)
    template = (HERE / "viewer21.html").read_text()
    with (folder / "comparacion.html").open("x") as f:
        f.write(template.replace("/*DATA*/", json.dumps(data, allow_nan=False)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    export(parser.parse_args().folder)
