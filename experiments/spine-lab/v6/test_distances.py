"""Synthetic tests for the bidirectional point-to-triangle audit."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest

from trasluz.core.hashing import HashMismatch, verify_sidecar, write_sidecar
from trasluz.mesh.surface import TriangleMesh

sys.path.insert(0, str(Path(__file__).resolve().parent))
from distances import _plane, compare, controls, run


def _archive(path, **meshes):
    arrays = {}
    for key, mesh in meshes.items():
        arrays[key + "__v"] = mesh.points.astype("<f4")
        arrays[key + "__f"] = mesh.triangles.astype("<i4")
    np.savez_compressed(path, **arrays)
    write_sidecar(path)
    return path


def test_remeshed_plane_eliminates_false_vertex_gap(tmp_path):
    result = controls(tmp_path)
    verify_sidecar(tmp_path / "distance_controls.json")
    same = result["remesh"]
    assert same["nearest_vertex_hd95_mm"] == 5
    assert same["hd95_mm"] == 0
    assert same["max_mm"] == 0
    assert same["correspondence_bound_mm"] is None
    assert same["partial_warning"]
    offset = result["remesh_offset"]
    assert offset["hd95_mm"] == pytest.approx(0.4)
    assert offset["surface_dice"] == {"0.1": 0.0, "0.25": 0.0, "0.5": 1.0, "1": 1.0}
    for direction in ("old_to_new", "new_to_old"):
        assert offset[direction]["mean_mm"] == pytest.approx(0.4)
        assert offset[direction]["area_mm2"] == pytest.approx(64.0)


def test_omitted_half_and_focal_outlier(tmp_path):
    result = controls(tmp_path)
    missing = result["half_field"]
    assert missing["new_to_old"]["max_mm"] == 0.0
    assert missing["old_to_new"]["mean_mm"] == pytest.approx(1.0)
    assert missing["old_to_new"]["max_mm"] == 4.0
    spike = result["local_bump"]
    assert spike["hd95_mm"] == 0.0
    assert spike["max_mm"] == spike["correspondence_bound_mm"] == 1.5
    assert 0 < spike["surface_dice"]["0.5"] < 1.0


@pytest.mark.parametrize("threshold", [0.1, 0.25, 0.5, 1.0])
def test_inclusive_tolerance_handles_quadrature_roundoff(threshold):
    for dz, expected in [(0.0, 1.0), (1e-6, 0.0)]:
        metrics, _ = compare(_plane(1, z=threshold + dz), _plane(8))
        assert metrics["surface_dice"][f"{threshold:g}"] == expected


def test_swapping_and_vertex_order():
    one = _plane(4)
    two = _plane(8)
    two.points[:, 2] = two.points[:, 0] / 16
    forward, field = compare(one, two)
    reverse, _ = compare(two, one)
    assert forward["old_to_new"] == reverse["new_to_old"]
    assert forward["surface_dice"] == reverse["surface_dice"]
    assert field.dtype == np.dtype("float32")
    np.testing.assert_allclose(field, two.points[:, 2], atol=1e-7)


def test_user_declared_partial_closed_surface():
    tetra = TriangleMesh(
        np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]]),
        np.array([[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]]),
    )
    assert not compare(tetra, tetra)[0]["partial_warning"]
    assert compare(tetra, tetra, partial=True)[0]["partial_warning"]


def test_archive_and_digest(tmp_path):
    old = _archive(tmp_path / "old.npz", part=_plane(1), omitted=_plane(4))
    new = _archive(tmp_path / "new.npz", part=_plane(4, z=0.4), extra=_plane(5))
    out = tmp_path / "test"
    run(old, new, out)
    verify_sidecar(out / "distances.json")
    report = json.loads((out / "distances.json").read_text())
    assert report["old_only"] == ["omitted"] and report["new_only"] == ["extra"]
    assert report["field_sha256"] == verify_sidecar(out / "distances.npz")
    with np.load(out / "distances.npz", allow_pickle=False) as z:
        assert z.files == ["part"] and z["part"].shape == (25,)
        np.testing.assert_allclose(z["part"], 0.4)
    old.write_bytes(b"changed")
    with pytest.raises(HashMismatch):
        run(old, new, out)


def test_unmatched_and_overwrite(tmp_path):
    a = _archive(tmp_path / "distances.npz", one=_plane(4))
    b = _archive(tmp_path / "other.npz", two=_plane(3))
    with pytest.raises(ValueError, match="No common"):
        run(a, b, tmp_path)
    with pytest.raises(ValueError, match="replace"):
        run(a, a, tmp_path)
    verify_sidecar(a)


@pytest.mark.parametrize("step", [0, -0.1, np.nan, np.inf, 1e-7])
def test_invalid_step(step):
    with pytest.raises(ValueError):
        compare(_plane(3), _plane(1), step)


def test_empty_degenerate_unused():
    mesh = _plane(3)
    for bad in [
        TriangleMesh(np.empty((0, 3)), np.empty((0, 3), int)),
        TriangleMesh(mesh.points, np.array([[1, 1, 1]])),
        TriangleMesh(mesh.points, mesh.triangles[:2]),
    ]:
        with pytest.raises(ValueError):
            compare(mesh, bad)
