"""Model-independent checks of the geometry review of a visible scene."""

import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).parent))
from contacts14 import _self, audit

from trasluz.mesh import TriangleMesh
from trasluz.mesh.contact import self_crossings
from trasluz.simulate.shapes import ball, box, joined


def sheet(size):
    return TriangleMesh(size * np.array([[-1, -1, 0], [1, -1, 0], [0, 1, 0]]), [[0, 1, 2]])


def test_touching_vs_nested_and_cache():
    big = box((0, 0, 0), (8, 8, 8))
    small = box((5, 0, 0), (2, 2, 2))
    assert audit({"a": big, "b": small}, set())["passed"]
    small.points[:, 0] -= 5
    r = audit({"a": big, "b": small}, set())
    assert json.loads(json.dumps(r))["pairs"] == [["a", "b"]]
    assert r["checks"][0]["contained"] == 1 and r["checks"][0]["crossings"] == 0
    r["checks"][0].clear()
    assert audit({"a": big, "b": small}, set())["checks"][0]["failed"]


def test_sheet_cut_and_containment():
    big = box((0, 0, 0), (6, 6, 6))
    a = audit({"a": big, "b": sheet(10)}, {"b"})
    b = audit({"a": sheet(1), "b": big}, {"a"})
    assert a["checks"][0]["touched"] and a["pairs"] == [["a", "b"]]
    assert b["checks"][0]["inside"] and b["pairs"] == [["a", "b"]]


def test_fold_and_partitioning():
    a = ball((0, 0, 0), 3, n=9)
    b = ball((2, 1, 1), 3, n=9)
    combined = joined(a, b)
    assert _self(combined, chunk=64) == len(self_crossings(combined)) > 0
    assert audit({"joined": combined}, set())["failures"]
    folded = TriangleMesh([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 2, 0]], [[0, 1, 2], [1, 0, 3]])
    assert audit({"s": folded}, {"s"})["parts"]["s"]["self_crossings"] == 1


def test_inventory():
    assert not audit({}, set())["passed"]
    with pytest.raises(ValueError, match="Unknown"):
        audit({}, {"a"})
    assert not audit({"sheet": sheet(1)}, set())["passed"]
    assert audit({"sheet": sheet(1)}, {"sheet"})["passed"]
    m = box((0, 0, 0), (3, 3, 3))
    inverted = TriangleMesh(m.points, m.triangles[:, ::-1])
    assert not audit({"bad": inverted}, set())["passed"]
    assert not audit({"closed": m}, {"closed"})["passed"]


def test_seeds_recompute_on_movement(tmp_path, monkeypatch):
    import contacts14 as checks

    from trasluz.core.hashing import HashMismatch, write_sidecar

    monkeypatch.setattr(checks, "_cache", {})
    m = {"a": box((0, 0, 0), (8, 8, 8)), "b": box((1, 0, 0), (2, 2, 2))}
    before = checks.audit(m, set())
    path = tmp_path / "source.json"
    path.write_text(json.dumps(before))
    write_sidecar(path)
    checks._cache.clear()
    checks.seed(path)
    original = checks._pair
    called = []

    def count(*args):
        called.append(True)
        return original(*args)

    monkeypatch.setattr(checks, "_pair", count)
    assert checks.audit(m, set()) == before and not called
    m["b"].points[:, 0] += 4
    assert checks.audit(m, set())["passed"] and called
    path.write_text("{}")
    with pytest.raises(HashMismatch):
        checks.seed(path)
    path.write_text(json.dumps({**before, "method": "other"}))
    write_sidecar(path)
    with pytest.raises(ValueError, match="method"):
        checks.seed(path)


def test_canonical_report(tmp_path, monkeypatch):
    import canonical
    import contacts14 as checks

    from trasluz.core.hashing import verify_sidecar, write_sidecar

    expected = {}
    for name in ("guide.json", "assembly.npz", "alternate.npz", "envelope.npz"):
        path = tmp_path / name
        path.write_text(name)
        expected[name] = write_sidecar(path)
    g = {"parts": {"a": {"open": False}}, "alternate": {"b": {"open": True}}}
    first = {"a": box((0, 0, 0), (10, 10, 10))}
    last = {"b": sheet(1)}
    monkeypatch.setattr(canonical, "states", lambda folder: (g, [first, first | last, last]))
    assert not checks.make(tmp_path)
    path = tmp_path / "contacts.json"
    verify_sidecar(path)
    report = json.loads(path.read_text())
    assert report["inputs"] == expected
    assert [r["passed"] for r in report["states"]] == [True, False, True]


def test_outside_requires_winding_and_three_unambiguous_rays():
    from contacts14 import _outside

    m = box((0, 0, 0), (4, 4, 4))
    inside = _outside(m, np.array([0.0, 0.0, 0.0]))
    assert not inside["outside"] and abs(inside["winding"]) == pytest.approx(1)
    assert inside["ray_counts"] == [1, 1, 1]
    outside = _outside(m, np.array([-3.0, 0.02, 0.05]))
    assert outside["outside"] and outside["ray_counts"] == [2, 0, 0]
    assert not _outside(m, m.points[0])["outside"]
    # The first ray lands on the cube corner, so parity is ambiguous.
    graze = _outside(m, np.array([-2.0, -2.0, -2.0]) - np.array([1, 0.382, 0.179]))
    assert graze["ray_counts"][0] is None and not graze["outside"]


def test_review_keeps_true_containment_and_signed_hits(monkeypatch):
    from types import SimpleNamespace

    import contacts14 as checks

    meshes = {"a": box((0, 0, 0), (1, 1, 1)), "b": box((0, 0, 0), (4, 4, 4))}
    raw = checks.audit(meshes, set())
    assert raw["checks"][0]["contained"] == 1
    assert checks.review_depths(meshes, raw)["pairs"] == [["a", "b"]]
    # Inject a misleading negative distance and a maximum of known magnitude.
    raw["checks"][0].update(contained=0, depth_mm=1.0)
    flags = [np.array([-3.0, 0.02, 0.05])]

    def artificial(*args):
        return SimpleNamespace(points=flags, signed=-np.ones(len(flags)))

    monkeypatch.setattr(checks, "_against", artificial)
    reviewed = checks.review_depths(meshes, raw)
    assert reviewed["passed"] and not reviewed["strict"]["passed"]
    assert raw["checks"][0]["failed"] and not reviewed["checks"][0]["failed"]
    # If any point is inside or the depth changed, the failure remains.
    flags.append(np.array([0.0, 0.0, 0.0]))
    assert not checks.review_depths(meshes, raw)["passed"]
    flags.pop()
    raw["checks"][0]["depth_mm"] = 2.0
    assert not checks.review_depths(meshes, raw)["passed"]
    raw["checks"][0].update(depth_mm=1.0, crossings=1)
    assert not checks.review_depths(meshes, raw)["passed"]
