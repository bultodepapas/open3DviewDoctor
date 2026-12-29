"""Rebuild a jointly accepted example, its three disc units and the offline viewer."""

import argparse
import json
from pathlib import Path

import numpy as np
from compare22 import ARMS, METHODS, provenance, recipe_path

# isort: split
import t
from assemble21 import assemble, score
from export21 import cards, encode, verified_glb
from protocol22 import DISCS, GROUPS, HERE, SIZE, review
from stress22 import trial
from surfaces21 import identity, surfaces, table_for

from trasluz.core.coords import gltf_m_to_lps_mm
from trasluz.core.hashing import sha256_bytes
from trasluz.core.recipe import Recipe
from trasluz.core.structures import State, Tier
from trasluz.core.volume import Volume
from trasluz.export.glb import GlbStructure
from trasluz.mesh import TriangleMesh
from trasluz.mesh.voxelise import revoxelise

TITLES = {
    "t": "V21T · Original",
    "w": "V22W · Borde y caras",
    "x": "V22X · Contraste local",
    "y": "V22Y · Votos de contorno",
}


def write_cards(folder, image, arm, disc=None):
    version = "V21T" if arm == "t" else "V22" + arm.upper()
    cards(folder, image, arm, disc)
    path = folder / "plan.json"
    plan = json.loads(path.read_text())
    en = f" / disc {disc}" if disc else ""
    es = f" / disco {disc}" if disc else ""
    plan["notice"] = [
        f"Synthetic illustration {version}{en}",
        f"Ilustración sintética {version}{es}",
    ]
    path.write_text(json.dumps(plan, allow_nan=False) + "\n")


def checkpoints(base, arr, steps):
    prior = base.copy()
    result = {"original": prior.copy()}
    for step in steps:
        key = step["key"]
        prior[prior == key] = 0
        prior[arr == key] = key
        if sha256_bytes(prior.tobytes()) != step["sha256"]:
            raise ValueError("An earlier review changed after it was locked")
        result[f"after_disc_{DISCS.index(key) + 1}"] = prior.copy()
    if not np.array_equal(prior, arr):
        raise ValueError("Assembly changed outside the recorded steps")
    return result


def export_arm(folder, obs, truth, base, order, row):
    arm = row["arm"]
    recipe = Recipe.model_validate_json(recipe_path(arm).read_bytes())
    arr, steps = (base, []) if arm == "t" else review(obs, base, METHODS[arm])
    if row["failed"] or row["steps"] != steps or row["sha256"] != sha256_bytes(arr.tobytes()):
        raise ValueError("Demo did not reproduce the evaluated steps")
    if any(row[k] != v for k, v in score(arr, truth).items()):
        raise ValueError("Scores changed")
    parts, failed = surfaces(arr, order)
    if failed:
        raise ValueError(f"Invalid surface: {failed}")
    table = table_for(order)
    items = [GlbStructure(s, parts[s.key][0], Tier.D, State.CARE) for s in table.structures]
    folder.mkdir()
    extras = {"arm": arm, "recipe_id": recipe.id, "synthetic": True, "seed": row["seed"]}
    nodes = verified_glb(folder / "model.glb", items, extras)
    write_cards(folder, obs.image, arm)
    meshes = []
    grid = Volume(arr, np.eye(4))
    for s in table.structures:
        node = nodes[s.key]
        xyz = gltf_m_to_lps_mm(node.points).astype("<f4")
        tri = node.triangles.astype("<u4")
        if not np.array_equal(revoxelise(TriangleMesh(xyz, tri), grid), arr == s.label):
            raise ValueError(f"GLB failed reprojection for {s.key}")
        meshes.append(
            {
                "label": s.label,
                "name": identity(s.label)[2],
                "color": [v / 255 for v in s.colour],
                "errors": row["part_xor"][s.label - 1],
                "xyz": encode(xyz, "<f4"),
                "tri": encode(tri, "<u4"),
            }
        )
    for i, k in enumerate(DISCS):
        unit = {k, *GROUPS[0][i : i + 2], *GROUPS[2][2 * i : 2 * i + 2]}
        chosen = [item for item in items if item.structure.label in unit]
        if len(chosen) != 5:
            raise ValueError("Incomplete comparison unit")
        path = folder / f"disc_{i + 1}"
        path.mkdir()
        extra = {**extras, "disc": i + 1}
        verified_glb(path / "model.glb", chosen, extra)
        verified_glb(
            path / "solo.glb", [item for item in chosen if item.structure.label == k], extra
        )
        write_cards(path, obs.image, arm, i + 1)
    np.savez_compressed(folder / "stages.npz", **checkpoints(base, arr, steps))
    (folder / "steps.json").write_text(json.dumps(steps, indent=2, allow_nan=False) + "\n")
    (folder / "instructions.en.txt").write_text(
        "\n\n".join(s.en for s in recipe.instructions) + "\n"
    )
    (folder / recipe_path(arm).name).write_bytes(recipe_path(arm).read_bytes())
    return {
        "id": arm,
        "name": TITLES[arm],
        "hidden": row["xor"]["disc"],
        "labels": encode(arr, "u1"),
        "meshes": meshes,
    }


def export(folder):
    meta = json.loads((folder / "manifest.json").read_text())
    frozen = provenance()
    if meta["sources"] != frozen["sources"] or meta["recipe_ids"] != frozen["recipe_ids"]:
        raise ValueError("Comparison inputs changed")
    seed = meta["demo"]
    obs, truth = trial(seed, "clean")
    base, assembly = assemble(obs, t.steps)
    order = [s["key"] for s in assembly]
    rows = json.loads((folder / "demo.json").read_text())
    data = {
        "seed": seed,
        "shape": SIZE,
        "image": encode(np.clip(obs.image * 255 / 210, 0, 255), "u1"),
        "truth": encode(truth, "u1"),
        "arms": [],
    }
    for arm in ARMS:
        (row,) = (
            r for r in rows if r["arm"] == arm and r["seed"] == seed and r["scenario"] == "clean"
        )
        data["arms"].append(export_arm(folder / arm, obs, truth, base, order, row))
        print("Verified", arm, flush=True)
    (folder / "t" / "assembly.json").write_text(json.dumps(assembly, indent=2) + "\n")
    # The shared display smoother may move a neighbour even if its labels are identical.
    changes = {}
    for variant in data["arms"][1:]:
        changes[variant["id"]] = [
            a["name"]
            for a, b in zip(data["arms"][0]["meshes"], variant["meshes"], strict=True)
            if a["label"] not in DISCS and (a["xyz"] != b["xyz"] or a["tri"] != b["tri"])
        ]
    (folder / "redrawn_neighbours.json").write_text(json.dumps(changes, indent=2) + "\n")
    template = (HERE / "viewer22.html").read_text()
    if template.count("/*DATA*/") != 1:
        raise ValueError("Expected one data slot")
    with (folder / "comparacion.html").open("x") as f:
        f.write(template.replace("/*DATA*/", json.dumps(data, allow_nan=False)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    export(parser.parse_args().folder)
