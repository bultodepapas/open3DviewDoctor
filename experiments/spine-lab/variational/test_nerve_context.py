"""Synthetic staged V14 solids, locked surfaces and guides."""

import json

import numpy as np
import pytest
from nerve_context import CORE, select
from reference import put, save

from trasluz.core.hashing import write_sidecar
from trasluz.core.structures import Structure, StructureTable
from trasluz.simulate.shapes import box


def cube(x, size=2):
    return box((x, 0, 0), (size,) * 3)


def stage(folder, candidates, overrides=None):
    core = {key: cube(-10 * i) for i, key in enumerate(CORE)}
    mesh = core | {k: m for k, (_, m) in candidates.items()}
    rows, parts = [], {}
    for i, key in enumerate(mesh, 1):
        group = candidates[key][0] if key in candidates else "bone"
        parts[key] = {
            "kind": {"vessel": "vein", "nerve": "nervous"}.get(group, group),
            "origin": "main",
            "state": "consistent",
            "clipped": False,
            "open": False,
            **(overrides or {}).get(key, {}),
        }
        rows.append(
            Structure(
                label=i,
                key=key,
                group=group,
                name_en=key,
                name_es=key,
                clinical_name=key,
                model="phantom",
            )
        )
    digest = save(folder / "assembly.npz", mesh)
    files = {"assembly.npz": digest}
    for name, obj in {
        "guide.json": {"parts": parts, "assembly": digest},
        "contacts.json": {"passed": True},
        "structures.json": StructureTable(structures=rows).model_dump(),
        "registration.json": {},
        "lineage.json": {},
        "cards.json": [],
        "volumes.json": {},
        "labels.nii.gz": {},
    }.items():
        files[name] = put(folder / name, obj)
    manifest = folder / "parent.json"
    put(manifest, {"edition": "V14", "files": files})
    return manifest, core


def test_export_precision_and_conflict_priority(tmp_path):
    original = cube(31.12345, 5)
    manifest, core = stage(
        tmp_path,
        {
            "a": ("muscle", original),
            "b": ("organ", cube(32)),
            "c": ("muscle", cube(10)),
            "d": ("organ", cube(20)),
            "e": ("vessel", cube(45)),
            "f": ("organ", cube(90, 0.000001)),
        },
    )
    core[CORE[0]] = cube(10, 5)
    guides = {"guide_01": cube(20, 5)}
    meshes, rows, report = select(manifest, tmp_path, core, guides)
    assert meshes.keys() == rows.keys() == {"a", "e"}
    assert rows["a"].group == "muscle"
    assert report["accepted"]["e"]["kind"] == "vein"
    assert report["passed"] and json.loads(json.dumps(report, allow_nan=False)) == report
    assert report["skipped"]["b"] == "Conflicts with a"
    assert CORE[0] in report["skipped"]["c"]
    assert "guide_01" in report["skipped"]["d"]
    assert "topology" in report["skipped"]["f"]
    expected = (original.points / 1000).astype("f").astype(float) * 1000
    np.testing.assert_array_equal(meshes["a"].points, expected)
    np.testing.assert_array_equal(meshes["a"].triangles, original.triangles)
    np.testing.assert_array_equal(core[CORE[0]].points, cube(10, 5).points)


def test_source_classes_and_status(tmp_path):
    manifest, core = stage(
        tmp_path,
        {
            "a": ("muscle", cube(10)),
            "b": ("organ", cube(20)),
            "c": ("organ", cube(30)),
            "d": ("nerve", cube(40)),
            "e": ("organ", cube(50)),
            "f": ("muscle", cube(60)),
            "g": ("organ", cube(70)),
        },
        {
            "a": {"origin": "inferred"},
            "b": {"kind": "bowel", "origin": "display_repair", "clipped": True},
            "c": {"state": "not_reliable"},
            "e": {"open": True},
            "f": {"kind": "tendon"},
            "g": {"kind": "muscle"},
        },
    )
    meshes, rows, report = select(manifest, tmp_path, core, {})
    assert meshes.keys() == rows.keys() == {"b"}
    assert report["accepted"]["b"]["clipped"]
    assert set(report["skipped"]) == {"a", "c", "d", "e", "f", "g"}


def test_reject_changed_inputs_and_invalid_fixed_scene(tmp_path):
    manifest, core = stage(tmp_path, {})
    other = tmp_path / "other.json"
    put(other, {"edition": "V14"})
    with pytest.raises(ValueError, match="Unmatched"):
        select(other, tmp_path, core, {})
    with pytest.raises(ValueError, match="locked scene"):
        select(manifest, tmp_path, core, {"guide_01": cube(0, 0.5)})
    path = tmp_path / "structures.json"
    path.write_text("{}")
    write_sidecar(path)
    with pytest.raises(ValueError, match="Changed original"):
        select(manifest, tmp_path, core, {})
