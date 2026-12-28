"""Public phantoms for the pipeline-to-review interface."""

import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from canonical import context_keys, match_mesh, matching
from export14 import item
from repair14 import change, issues, relax
from web14 import projected

from trasluz.core.coords import lps_mm_to_gltf_m
from trasluz.core.structures import State, Tier
from trasluz.core.volume import Volume
from trasluz.mesh import TriangleMesh
from trasluz.simulate.shapes import box


def test_no_duplicate_families():
    keys = ["renal_A", "posterior_body_outline", "bowel_fragment_5", "ilium_B", "gluteus_medius_A"]
    assert context_keys(["kidney_right", "hip_left", "colon"], keys) == [
        "posterior_body_outline",
        "gluteus_medius_A",
    ]
    assert context_keys(["renal_A", "gluteus_medius_left", "ilium_A"], keys) == [
        "posterior_body_outline"
    ]


def test_binding_rejects_same_shape_with_different_image_or_frame():
    grid = Volume(np.zeros((3, 4, 5)), np.diag([1.0, 2.0, 3.0, 1.0]))
    images = {"volume_sha256": "a", "shape": grid.shape, "affine_lps": grid.affine.tolist()}
    stacks = {"source": {"accepted": True, "matrix": np.eye(4), "hash": "a"}}
    matching(images, stacks, grid, "a")
    with pytest.raises(ValueError):
        matching(images, stacks, grid, "b")
    images["affine_lps"][0][0] *= -1
    with pytest.raises(ValueError):
        matching(images, stacks, grid, "a")


def test_asymmetric_mesh_and_index_order():
    m = box((7, 9, -11), (8, 3, 2))
    node = SimpleNamespace(triangles=m.triangles, points=lps_mm_to_gltf_m(m.points).astype("f"))
    assert match_mesh(m, node) < 1e-4
    node.points[:, 0] *= -1
    with pytest.raises(ValueError, match="Surface"):
        match_mesh(m, node)
    node.triangles = m.triangles[:, ::-1]
    with pytest.raises(ValueError, match="Topology"):
        match_mesh(m, node)


def test_zero_motion_and_guard():
    m = box((1, 1, 1), (10, 10, 10))
    initial = m.points.copy()
    locked = np.ones(len(initial), bool)
    assert relax(m, issues(m), locked) is m
    assert not change(m, m, locked)["moved_vertices"]
    shifted = TriangleMesh(initial + 0.01, m.triangles)
    with pytest.raises(ValueError, match="shared"):
        change(m, shifted, locked)
    with pytest.raises(ValueError, match="budget"):
        change(m, TriangleMesh(initial + 1, m.triangles), ~locked)


def test_locked_fold_cannot_be_accepted():
    folded = TriangleMesh([[0.0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 2, 0]], [[0, 1, 2], [1, 0, 3]])
    flags = issues(folded)
    assert len(flags) == 1
    with pytest.raises(ValueError, match="Bounded"):
        relax(folded, flags, np.ones(4, bool))


def test_extra_never_upgraded_or_given_a_study_label():
    m = box((3, 1, 5), (2, 3, 2))
    meta = {
        "color": [0.2, 0.4, 0.8],
        "label": "phantom",
        "tier": "D",
        "state": "check_with_care",
        "scope": "partial",
        "clipped": True,
        "open": False,
        "layer": "Phantom",
    }
    lineage = {"context": ["x"]}
    ob = item("x", m, meta, {}, lineage, 42)
    assert ob.mesh_facts["origin"] == "inferred" and ob.partial
    assert ob.tier == Tier.D and ob.state == State.CARE
    with pytest.raises(ValueError, match="upgraded"):
        item("x", m, {**meta, "tier": "B"}, {}, lineage, 42)


def test_repaired_overlay_bound_to_input(tmp_path, monkeypatch):
    import web14

    monkeypatch.setattr(web14, "candidates", lambda _: ({}, {"x": [1, 2]}))
    monkeypatch.setattr(
        web14, "document", lambda _: {"display_repairs": {"x": {}}, "original_assembly": "hash"}
    )
    monkeypatch.setattr(web14, "sealed", lambda _: "bad")
    with pytest.raises(ValueError, match="overlay"):
        projected(tmp_path)
    monkeypatch.setattr(web14, "sealed", lambda _: "hash")
    monkeypatch.setattr(web14, "surfaces", lambda _: {"x": 4})
    assert projected(tmp_path)[1]["x"] == [1, 2, 2, 4]


def test_no_overwriting_baseline_and_no_automatic_contact_waiver(tmp_path, monkeypatch):
    import build14

    raw = tmp_path / "original"
    out = tmp_path / "merged"
    monkeypatch.setattr(build14, "folder", lambda _: raw)
    monkeypatch.setattr(build14, "build", lambda *args: None)
    monkeypatch.setattr(build14, "make", lambda _: False)
    monkeypatch.setattr(
        build14,
        "document",
        lambda _: {"states": [{"failures": ["a conflicts with b"]}, {"passed": True}]},
    )
    with pytest.raises(ValueError, match="topology conflict"):
        build14.assemble(None, None, out, None)
    assert not out.exists()
    raw.mkdir()
    with pytest.raises(FileExistsError):
        build14.assemble(None, None, out, None)


def test_replay_binds_original_before_voxel_check_and_stops_on_drift(tmp_path, monkeypatch):
    import build14
    import web14
    from canonical import put, sealed

    raw, out = tmp_path / "baseline", tmp_path / "repaired"

    def stage(run, review, dest):
        dest.mkdir()
        put(dest / "assembly.npz", {"original": True})
        put(dest / "contacts.json", {"states": [{"failures": ["a self-crossings"]}]})

    def fix(src, dest):
        dest.mkdir()
        origin = sealed(src / "assembly.npz")
        put(dest / "lineage.json", {"original_assembly": origin, "display_repairs": {"a": {}}})

    def changed(dest, _, lineage):
        assert sealed(dest / "reference-display.npz") == lineage["original_assembly"]
        return {"a": {"centres_changed": 1}}

    monkeypatch.setattr(build14, "folder", lambda _: raw)
    monkeypatch.setattr(build14, "build", stage)
    monkeypatch.setattr(build14, "make", lambda path: path == out)
    monkeypatch.setattr(build14, "repair", fix)
    monkeypatch.setattr(build14, "surfaces", lambda _: {})
    monkeypatch.setattr(build14, "voxel_changes", changed)
    monkeypatch.setattr(web14, "cuts", lambda *args: None)
    monkeypatch.setattr(web14, "pack", lambda _: None)
    monkeypatch.setattr(web14, "bindings", lambda _: {})
    with pytest.raises(ValueError, match="voxel centre membership"):
        build14.assemble(None, None, out, None)


def test_minimal_report_binds_level_and_escapes_labels(tmp_path):
    from canonical import put, sealed
    from overview14 import overview

    put(
        tmp_path / "guide.json",
        {"context": [], "parts": {"disc": {"label": "a < b", "related": ["a", "b"]}}},
    )
    put(tmp_path / "lineage.json", {"parts": {"disc": {}}})
    overview(tmp_path)
    assert sealed(tmp_path / "index.html")
    text = (tmp_path / "index.html").read_text()
    assert "a &lt; b" in text and "a < b" not in text
    assert all("viewer.html#junctions/disc/" + str(i) in text for i in range(3))
