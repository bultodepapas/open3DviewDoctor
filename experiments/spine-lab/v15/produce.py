"""Bind validated stand-in designs to the native grid and the app's checked scene exporter."""

import argparse
import json
import os
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from loft import stack, transform
from session import CODES, HERE, inputs, replay

from trasluz.app import scenes
from trasluz.app.spine_trials import TRIALS
from trasluz.core.coords import gltf_m_to_lps_mm
from trasluz.core.hashing import verify_sidecar, write_sidecar
from trasluz.core.recipe import Recipe
from trasluz.core.structures import State, Structure, Tier
from trasluz.core.volume import load_nifti
from trasluz.export import GlbStructure, read_glb, write_glb
from trasluz.mesh import TriangleMesh

sys.path.insert(0, str(HERE.parent / "v14"))
from contacts14 import audit


def read(p):
    return json.loads(p.read_bytes())


def save(p, data):
    with p.open("x") as f:
        json.dump(data, f, indent=2, ensure_ascii=False, allow_nan=False)
    return write_sidecar(p)


def frame(base, volumes):
    cards = inputs(base)
    source = volumes / "source.nii.gz"
    reg = base / "registration.json"
    if verify_sidecar(reg) != read(base / "manifest.json")["files"]["registration.json"]:
        raise ValueError("Unbound registration")
    meta = read(reg)["stacks"]["source"]
    if not meta["accepted"] or verify_sidecar(source) != meta["hash"]:
        raise ValueError("Unbound volume")
    image = load_nifti(source)
    n = image.shape[2]
    home = image.affine.copy()
    for k in range(n):
        a = home.copy()
        a[:3, 3] += k * a[:3, 2]
        if not np.allclose(a, cards["source", k + 1]["matrix"], atol=1e-5, rtol=0):
            raise ValueError("Image origin or orientation changed")
    home[:3, 3] += home[:3, 0] * 200 + home[:3, 2] * (n // 2)
    return home


def world(doc, affine):
    return {k: transform(m, affine) for k, m in stack(doc).items()}


def glb(path, meshes, recipe):
    items = []
    for i, (key, m) in enumerate(meshes.items(), 1):
        disc = key.startswith("disc")
        j = key.split("_")[-1]
        title = ("Disc " if disc else "Body ") + j
        part = Structure(
            label=i,
            key=key,
            clinical_name=title,
            name_en=title + " (illustration)",
            name_es=("Disco " if disc else "Cuerpo ") + j + " (ilustración)",
            model=recipe.id,
            group="Discs" if disc else "Bodies",
            colour=(49, 187, 174) if disc else (237, 218, 184),
        )
        items.append(
            GlbStructure(
                part, m, Tier.D, State.CARE, mesh_facts={"origin": "inferred", "measured": False}
            )
        )
    omitted = write_glb(items, path, asset_extras={"recipe_id": recipe.id, "illustration": True})
    nodes, asset = read_glb(path)
    if omitted or nodes.keys() != meshes.keys() or asset.get("recipe_id") != recipe.id:
        raise ValueError("Wrong inventory or recipe")
    reopened = {}
    for k, node in nodes.items():
        ref = meshes[k]
        m = TriangleMesh(gltf_m_to_lps_mm(node.points), node.triangles)
        if not (
            node.extras["tier"] == "D"
            and node.extras["state"] == State.CARE.value
            and np.array_equal(ref.triangles, m.triangles)
            and np.linalg.norm(ref.points - m.points, axis=1).max() < 1e-4
        ):
            raise ValueError("Export changed geometry or status")
        reopened[k] = m
    write_sidecar(path)
    return reopened


def scene(folder, recipe, source, meshes):
    # A temporary studio input with just one verified volume. No fake run or fidelity report.
    with TemporaryDirectory(dir=folder) as name:
        tmp = Path(name)
        actual = glb(tmp / "model.glb", meshes, recipe)
        results = audit(actual, set())
        if not results["passed"]:
            raise ValueError(results["failures"])
        (tmp / "ingest").mkdir()
        image = tmp / "ingest/source.nii.gz"
        shutil.copyfile(source, image)
        if write_sidecar(image) != verify_sidecar(source):
            raise ValueError("Copy changed")
        save(tmp / "ingest/study.json", {"series": [{"stacks": [{"volume_file": image.name}]}]})
        target = scenes.build(
            tmp, recipe.blender, source=None, out=tmp, limits=scenes.Limits(), images=True
        )
        for path in (tmp / "model.glb", target):
            shutil.copyfile(path, folder / path.name)
            write_sidecar(folder / path.name)
        return results


def produce(base, volumes, folder, code):
    root = folder / code
    recipe = Recipe.model_validate_json((root / "recipe.json").read_bytes())
    if recipe != TRIALS[CODES.index(code)]:
        raise ValueError("Recipe changed")
    turns = replay(base, root, code)
    design = read(root / "design.json")
    if any((root / n).exists() for n in ["model.glb", "scene.blend", "checked.json"]):
        raise FileExistsError("Existing edition")
    matrix = frame(base, volumes)
    meshes = world(design, matrix)
    result = scene(root, recipe, volumes / "source.nii.gz", meshes)
    files = {
        "scene.blend",
        "model.glb",
        "design.json",
        "recipe.json",
        *[p.name for p in root.glob("step-*.json")],
    }
    hashes = {name: write_sidecar(root / name) for name in sorted(files)}
    save(
        root / "checked.json",
        {
            "recipe": recipe.id,
            "affine": matrix.tolist(),
            "source": verify_sidecar(volumes / "source.nii.gz"),
            "checks": result,
            "inputs": hashes,
            "turns": turns,
            "blender_reopened": True,
            "standin": True,
        },
    )
    print(code, len(meshes), "objects", len(result["checks"]), "pairs, scene reopened", flush=True)


def checkpoints(base, volumes, folder):
    """Export the intermediate designs using the same studio settings as their final scene."""
    root = folder / "D"
    verify_sidecar(root / "checked.json")
    record = read(root / "checked.json")
    recipe = TRIALS[CODES.index("D")]
    matrix = frame(base, volumes)
    if (
        record["recipe"] != recipe.id
        or verify_sidecar(volumes / "source.nii.gz") != record["source"]
        or not np.array_equal(matrix, record["affine"])
    ):
        raise ValueError("Mismatched draft")
    for n in range(5):
        path = root / f"step-{n + 1}.json"
        digest = verify_sidecar(path)
        if digest != record["inputs"][path.name]:
            raise ValueError("Stale checkpoint")
        dest = root / f"review-{n}"
        dest.mkdir(mode=0o700)
        meshes = world(read(path), matrix)
        results = scene(dest, recipe, volumes / "source.nii.gz", meshes)
        save(
            dest / "checked.json",
            {
                "source": digest,
                "checks": results,
                "inputs": {
                    name: verify_sidecar(dest / name) for name in ("scene.blend", "model.glb")
                },
            },
        )
        print("Reopened checkpoint", n, flush=True)


if __name__ == "__main__":
    os.umask(0o077)
    p = argparse.ArgumentParser()
    p.add_argument("base", type=Path)
    p.add_argument("volumes", type=Path)
    p.add_argument("root", type=Path)
    p.add_argument("codes", nargs="?", default=CODES)
    p.add_argument("--checkpoints", action="store_true")
    a = p.parse_args()
    if a.checkpoints:
        checkpoints(a.base, a.volumes, a.root)
        raise SystemExit(0)
    for code in a.codes:
        if code not in CODES:
            raise ValueError("Unknown recipe")
        produce(a.base, a.volumes, a.root, code)
