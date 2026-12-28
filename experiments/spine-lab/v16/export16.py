"""Export only the replayed designs. Validate each archived checkpoint independently."""

import argparse
import os
from pathlib import Path

import numpy as np
from controls import CODES, PRIOR, affine_of, combine, previous_context
from hybrid import reproduce
from produce import frame, read, save, scene, world
from session import inputs

from trasluz.app.spine_trials import HYBRIDS
from trasluz.core.coords import gltf_m_to_lps_mm
from trasluz.core.hashing import verify_sidecar, write_sidecar
from trasluz.core.recipe import Recipe
from trasluz.export import read_glb
from trasluz.mesh import TriangleMesh


def load_verified(folder, recipe, matrix, doc):
    verify_sidecar(folder / "checked.json")
    checked = read(folder / "checked.json")
    if (
        not checked["checks"]["passed"]
        or not checked["blender_reopened"]
        or checked["recipe"] != recipe.id
    ):
        raise ValueError("Unchecked export")
    for name in ("scene.blend", "model.glb"):
        if verify_sidecar(folder / name) != checked["files"][name]:
            raise ValueError("Changed export")
    nodes, asset = read_glb(folder / "model.glb")
    meshes = world(doc, matrix)
    if asset["recipe_id"] != recipe.id or meshes.keys() != nodes.keys():
        raise ValueError("Wrong recipe or inventory")
    result = {}
    for key, node in nodes.items():
        mesh = TriangleMesh(gltf_m_to_lps_mm(node.points), node.triangles)
        expected = meshes[key]
        if not (
            node.extras["tier"] == "D"
            and np.array_equal(expected.triangles, mesh.triangles)
            and np.max(np.linalg.norm(expected.points - mesh.points, axis=1)) < 1e-4
        ):
            raise ValueError("Control reconstruction and GLB disagree")
        result[key] = mesh
    return result


def documents(folder, code, lib):
    decisions = [read(folder / f"step-{tag}.json") for tag in (1, 2, "final")]
    designs = [combine(code, d, lib) for d in decisions]
    if code == "G" and decisions[0]["profiles"] != decisions[1]["profiles"]:
        raise ValueError("G must keep profiles fixed for the depth trial")
    if designs[-1] != read(folder / "design.json"):
        raise ValueError("Unbound final design")
    if (
        code == "G"
        and len(set("".join(decisions[-1][k] for k in ("profiles", "depths", "walls")))) < 2
    ):
        raise ValueError("Single donor")
    return dict(zip(("first", "second", "."), designs, strict=True))


def publish(base, previous, volumes, root, code):
    folder = root / code
    recipe = HYBRIDS[CODES.index(code)]
    if recipe != Recipe.model_validate_json((folder / "recipe.json").read_bytes()):
        raise ValueError("Different brief")
    matrix = frame(base, volumes)
    if not np.allclose(affine_of(inputs(base)), matrix, rtol=0, atol=1e-5):
        raise ValueError("Mismatched image origin")
    lib = previous_context(base, previous)
    turns = reproduce(base, root, code, previous)
    source = volumes / "source.nii.gz"
    designs = documents(folder, code, lib)
    if any(
        (folder / tag / n).exists()
        for tag in designs
        for n in ("scene.blend", "model.glb", "checked.json")
    ):
        raise FileExistsError("Use a fresh directory")
    for tag, doc in designs.items():
        dest = folder / tag
        if tag != ".":
            dest.mkdir(mode=0o700)
        checks = scene(dest, recipe, source, world(doc, matrix))
        record = {
            "files": {n: verify_sidecar(dest / n) for n in ("model.glb", "scene.blend")},
            "checks": checks,
            "blender_reopened": True,
            "recipe": recipe.id,
            "stage": tag,
        }
        save(dest / "checked.json", record)
        items = load_verified(dest, recipe, matrix, doc)
        print(code, tag, len(items), "objects verified", flush=True)
    files = {p.name: write_sidecar(p) for p in folder.glob("*.json") if p.name != "checked.json"}
    for tag in designs:
        p = folder / tag / "checked.json"
        files[str(p.relative_to(folder))] = verify_sidecar(p)
    save(
        folder / "edition.json",
        {
            "files": files,
            "turns": turns,
            "matrix": matrix.tolist(),
            "source": verify_sidecar(source),
            "previous": {k: verify_sidecar(previous / k / "checked.json") for k in PRIOR},
            "reference": verify_sidecar(base / "manifest.json"),
        },
    )


def reopen(base, previous, root):
    lib = previous_context(base, previous)
    results = {}
    for code, recipe in zip(CODES, HYBRIDS, strict=True):
        folder = root / code
        verify_sidecar(folder / "edition.json")
        rec = read(folder / "edition.json")
        if rec["reference"] != verify_sidecar(base / "manifest.json") or any(
            rec["previous"][k] != verify_sidecar(previous / k / "checked.json") for k in PRIOR
        ):
            raise ValueError("Changed parents")
        for name, digest in rec["files"].items():
            if (
                not (folder / name).resolve().is_relative_to(folder.resolve())
                or verify_sidecar(folder / name) != digest
            ):
                raise ValueError("Stale edition")
        for tag, doc in documents(folder, code, lib).items():
            key = code + {"first": "1", "second": "2", ".": ""}[tag]
            results[key] = load_verified(folder / tag, recipe, np.array(rec["matrix"]), doc)
    return results


if __name__ == "__main__":
    os.umask(0o077)
    p = argparse.ArgumentParser()
    for key in ("base", "previous", "volumes", "root"):
        p.add_argument(key, type=Path)
    p.add_argument("code", choices=CODES)
    a = p.parse_args()
    publish(a.base, a.previous, a.volumes, a.root, a.code)
