"""Synthetic controls for the bounded surface fairing candidates."""

import json

import numpy as np
import pytest
from fairing import FEATURE, LIMIT_MM, UNIFORM, candidate, phantom, propose, read, residual, run
from scipy.spatial.transform import Rotation

from trasluz.core.hashing import HashMismatch, verify_sidecar, write_sidecar
from trasluz.mesh.surface import TriangleMesh


@pytest.fixture
def example():
    return phantom(1600, 0.18, [0.43, 0.6, 1], 0.235, 0.34)


@pytest.mark.parametrize("recipe", [UNIFORM, FEATURE])
def test_retains_topology_and_bounds_exported_motion(example, recipe):
    truth, mesh = example
    original = mesh.points.copy()
    result, stats = candidate(mesh, recipe)
    np.testing.assert_array_equal(result.triangles, mesh.triangles)
    np.testing.assert_array_equal(result.points.astype("f"), result.points)
    np.testing.assert_array_equal(mesh.points, original)
    movement = np.linalg.norm(result.points - mesh.points, axis=1)
    assert movement.max() == stats["max_mm"]
    assert 0 < movement.max() <= LIMIT_MM
    assert stats["min_projected_area_ratio"] >= 0.25
    assert residual(truth, truth, 0.18)["rms_mm"] < 1e-12


@pytest.mark.parametrize("recipe", [UNIFORM, FEATURE])
def test_proposal_is_rigid_motion_equivariant(example, recipe):
    _, mesh = example
    r = Rotation.from_rotvec([0.3, 0.9, -0.27]).as_matrix()
    moved = TriangleMesh(mesh.points @ r + [2.1, -12.8, 42.6], mesh.triangles)
    np.testing.assert_allclose(propose(moved, **recipe), propose(mesh, **recipe) @ r, atol=5e-12)


def test_feature_motion_remains_normal(example):
    _, mesh = example
    tangent = np.cross(propose(mesh, **FEATURE), mesh.point_normals())
    assert np.linalg.norm(tangent, axis=1).max() < 1e-12


def test_open_and_inverted_meshes_fail(example):
    _, mesh = example
    for faces in [mesh.triangles[:-1], mesh.triangles[:, ::-1]]:
        with pytest.raises(ValueError, match="watertight"):
            candidate(TriangleMesh(mesh.points, faces), UNIFORM)


def test_rejects_imprecise_origin(example):
    _, mesh = example
    with pytest.raises(ValueError, match="precision"):
        candidate(TriangleMesh(mesh.points + 1e7, mesh.triangles), FEATURE)


def test_experiment_controls_and_outputs(tmp_path, example):
    _, mesh = example
    source = tmp_path / "source.npz"
    np.savez_compressed(
        source, cell__v=mesh.points, cell__f=mesh.triangles, cell__s=np.ones(len(mesh.points))
    )
    out = tmp_path / "results"
    with pytest.raises(HashMismatch):
        run(source, out)
    source_hash = write_sidecar(source)
    results = run(source, out)
    assert results["input_sha256"] == source_hash == verify_sidecar(source)
    assert results["tuning"]["best"] == FEATURE
    assert len(results["tuning"]["score_mm"]) == 12
    scores = results["control"]["mean"]
    assert scores["feature"]["peak_rms_mm"] < scores["uniform"]["peak_rms_mm"]
    assert scores["feature"]["volume_error_pct"] < scores["uniform"]["volume_error_pct"]
    assert scores["feature"]["rms_mm"] < scores["unchanged"]["rms_mm"]
    clean = results["control"]["clean"]
    assert clean["unchanged"]["rms_mm"] < clean["feature"]["rms_mm"] < clean["uniform"]["rms_mm"]
    verify_sidecar(out / "fairing.json")
    assert not json.loads((out / "fairing.json").read_text())["failures"]
    for method in ("uniform", "feature"):
        path = out / f"fair_{method}.npz"
        assert verify_sidecar(path) == results["models"][method]["sha256"]
        with np.load(path, allow_pickle=False) as arrays:
            assert set(arrays.files) == {"cell__v", "cell__f"}
        np.testing.assert_array_equal(read(path)["cell"].triangles, mesh.triangles)
    with pytest.raises(FileExistsError):
        run(source, out)
