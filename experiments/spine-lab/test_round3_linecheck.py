"""Geometric and sampling controls for in-plane contrast tests. All arrays are invented."""

import json

import numpy as np
import pytest
from round3_linecheck import MODELS, _sample, _segments, evaluate

from trasluz.core.volume import Volume
from trasluz.mesh import TriangleMesh


def frame():
    # One edge at 20 mm in the middle acquired slice. The neighbours disagree by design.
    data = np.zeros((80, 120, 3), dtype="f")
    for k, i in enumerate([30, 40, 55]):
        data[i, :, k] = 50
        data[i + 1 :, :, k] = 100
    return Volume(data, np.diag([0.5, 0.25, 5, 1]))


def panel(x=20, tilt=0, cuts=(4, 24), z=5):
    # Centre always at x, z. A steep tilt exercises projections close to grazing angle.
    v = [[x + tilt * d, y, z + d] for y in cuts for d in (-1, 1)]
    f = [[2 * i + a for a in face] for i in range(len(cuts) - 1) for face in [[0, 1, 2], [1, 3, 2]]]
    return TriangleMesh(v, f)


def compare(*meshes, image=None, matrix=None):
    models = {k: {"panel": m} for k, m in zip(MODELS, meshes, strict=True)}
    return evaluate(models, image or frame(), np.eye(4) if matrix is None else matrix)


def test_unsigned_peak_distances_and_displaced_control():
    result = compare(panel(), panel(18.5), panel(21.5))
    aligned, minus, plus = result["summary"].values()
    assert result["parts"]["panel"]["planes_zero_based"] == [1]
    assert aligned["mean_mm"] == pytest.approx(0)
    assert aligned["detected"] == aligned["on_edge"] == 1
    assert aligned["displaced"] == 0
    for shifted in (minus, plus):
        assert shifted["mean_mm"] == pytest.approx(1.5)
        assert shifted["detected"] == 1
        assert shifted["on_edge"] == 0
        assert shifted["displaced"] == pytest.approx(0.5)


def test_grazing_triangles_and_uneven_tessellation_have_equal_weight():
    dense = panel(tilt=12, cuts=np.r_[np.linspace(4, 5, 101), 24])
    results = compare(panel(), panel(tilt=-10), dense)
    for row in results["parts"]["panel"]["models"].values():
        assert row["profile_mm"] == pytest.approx(20)
        assert row["on_edge"] == pytest.approx(1)
        assert row["mean_mm"] == pytest.approx(0, abs=1e-7)
    # Verify quadrature on a diagonal with anisotropic pixels.
    a = np.array([[0, 0], [1, 1]])
    b = np.array([[1, 1], [3, 4]])
    _, normals, weights = _sample(a, b, np.array([2.0, 1.0]))
    assert weights.sum() == pytest.approx(np.sqrt(5) + 5)
    assert np.max(weights) <= 0.25
    np.testing.assert_allclose(np.linalg.norm(normals, axis=1), 1)


def test_registration_and_oblique_affine():
    image = frame()
    rt = np.array([[1, 0, 0, 10], [0, 0, -1, 5], [0, 1, 0, 3], [0, 0, 0, 1]], dtype=float)
    moved = Volume(image.data, rt @ image.affine)
    aligned = compare(*([panel()] * 3), image=moved, matrix=rt)
    assert aligned["summary"]["reference"]["on_edge"] == 1
    with pytest.raises(ValueError, match="reflection"):
        compare(*([panel()] * 3), matrix=np.diag([-1, 1, 1, 1]))


def test_reject_no_signal_or_no_common_plane_and_keep_coverage():
    vol = frame()
    vol.data[:, :, 1] = 0
    flat = compare(*([panel()] * 3), image=vol)
    assert flat["common_parts"] == []
    assert flat["parts"]["panel"]["models"]["reference"]["detected"] == 0
    assert flat["summary"]["final"]["mean_mm"] is None
    mismatch = compare(panel(), panel(), panel(x=27.5, z=10))
    assert mismatch["common_parts"] == []
    assert mismatch["parts"]["panel"]["models"]["final"]["available_mm"] == pytest.approx(20)
    assert mismatch["parts"]["panel"]["models"]["final"]["profile_mm"] == 0
    border = compare(panel(), panel(), panel(x=2))
    assert border["common_parts"] == []
    json.dumps([flat, mismatch, border], allow_nan=False)


def test_zero_length_intersections_and_shared_edges():
    xyz = np.array([[0, 0, 0], [0, 1, 0], [0, 0, 1], [1, 1, 1], [1, 0, 1]], dtype=float)
    faces = np.array([[0, 1, 2], [1, 0, 3], [0, 2, 4]])
    a, b = _segments(xyz, faces, 0)
    *_, w = _sample(a, b, np.ones(2))
    assert w.sum() == pytest.approx(1)
    a, b = _segments(xyz, faces, 1)
    *_, w = _sample(a, b, np.ones(2))
    assert not len(w)
