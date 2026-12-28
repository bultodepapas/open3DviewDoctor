"""Synthetic regression tests. No input archive or Blender installation required."""

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).parent))
from disc13 import guarded, profile, rim_votes, slab, wall
from prepare13 import consistent
from profiles13 import supported

from trasluz.core.volume import Volume
from trasluz.mesh.surface import TriangleMesh


def simplex():
    return TriangleMesh(
        np.array([[0.0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]]),
        np.array([[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]]),
    )


def test_unknown_darkness_has_no_vote():
    vol = Volume(np.zeros((21, 22, 3), "f"), np.eye(4))
    p = np.array([[10.0, 10, 1]])
    assert profile(vol, 1, p, np.array([[1.0, 0, 0]])).item() == 0


def test_disagreeing_and_single_views():
    assert np.allclose(rim_votes([[1.1, 0, 1.2], [0, 0, 1.0], [2.3, 0.4, 0]]), [0, 0, 1.1])


def test_slab_excludes_gaps_and_out_of_field():
    v = Volume(np.zeros((10, 10, 4)), np.diag([1.0, 1, 5, 1]))
    _, covered = slab(v, np.array([[2.0, 2, 3], [2, 2, 2.5], [2, 2, 5], [10, 2, 5]]), 4.0)
    assert covered.tolist() == [True, False, True, False]


@pytest.mark.parametrize("sign", [-1, 1])
def test_opposing_wall(sign):
    pts = np.array([[-2.0, -2, sign * 2], [2, -2, sign * 2], [0, 2, sign * 2]])
    m = TriangleMesh(np.vstack([pts, pts * 2]), np.array([[0, 1, 2], [3, 4, 5]]))
    result = wall(m, np.zeros(3), np.eye(3), sign, np.array([[0.0, 0], [7, 7]]))
    assert result[0] == pytest.approx(2.0)
    assert np.isinf(result[1])


def test_no_update_without_observations():
    m = simplex()
    test = supported(m, np.ones_like(m.points), [np.zeros((4, 6))], [])
    assert np.array_equal(test.points, m.points)


def test_preserve_index_set():
    m = simplex()
    consistent({"d": m}, {"d": m})
    with pytest.raises(ValueError, match="Indexed"):
        consistent({"d": m}, {"d": TriangleMesh(m.points, m.triangles[::-1])})
    with pytest.raises(ValueError, match="inventory"):
        consistent({"d": m}, {})


def test_guard_limits_large_step_and_protects_faces():
    m = simplex()
    barrier = TriangleMesh(m.points + [1.4, 0, 0], m.triangles)
    shift = np.zeros_like(m.points)
    shift[1, 0] = 4.0
    change = guarded(m, shift, [barrier])
    assert 1.0 < change.points[1, 0] < 1.4
    assert np.all(np.sum(change.area_vectors() * m.area_vectors(), axis=1) > 0)


@pytest.mark.parametrize("inferred", [False, True])
def test_illustrative_export_discloses_the_inference(tmp_path, inferred):
    from export13 import export
    from prepare13 import put, save

    from trasluz.core.hashing import write_sidecar
    from trasluz.export import read_glb

    outputs = tmp_path / "variant"
    outputs.mkdir()
    parts = {"disc": simplex()}
    scene = outputs / "anatomia.blend"
    scene.write_bytes(b"mock verified scene")
    fingerprint = write_sidecar(scene)
    labels = {
        "disc": {
            "kind": "disc",
            "layer": "Spine",
            "label": "Disc",
            "color": [0.2, 0.6, 0.6],
            "open": False,
            "scope": "Review",
            "clipped": False,
        }
    }
    inputs = {
        "guide.json": put(outputs / "guide.json", {"parts": labels}),
        "assembly.npz": save(outputs / "assembly.npz", parts),
        "envelope.npz": save(outputs / "envelope.npz", parts),
    }
    put(
        outputs / "reopened.json",
        {"hash": fingerprint, "inputs": inputs, "intersections": {"passed": True}},
    )
    export(outputs, inferred)
    nodes, meta = read_glb(outputs / ("anatomia.glb" if inferred else "reviewed.glb"))
    record = nodes["disc"].extras
    assert meta["inferred_attachments"] == inferred
    assert record["tier"] == ("D" if inferred else "C")
    assert record["mesh"]["origin"] == ("inferred" if inferred else "modelled")
