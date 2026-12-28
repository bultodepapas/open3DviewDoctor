"""No case data or Blender required."""

import sys
from pathlib import Path

import numpy as np
import pytest

from trasluz.simulate.shapes import ball, box

sys.path.insert(0, str(Path(__file__).resolve().parent))
from arc04 import anchor, pick, profile

# isort: split
from axial04 import responses
from limits04 import Limits, segments
from refine04 import TriangleMesh, choose, split
from second04 import detach, shared, soften
from sections04 import qualified
from signals04 import query


def test_choose_prior_on_missing_or_contradictory_controls():
    t = [{"mae": [2, 1, 0]}]
    reject = [{"mae": [0.1, 0.5, 2]}]
    assert choose({"source": t, "t1": t, "stir": []}) == 0
    assert choose({"source": t, "t1": reject, "stir": reject}) == 0
    assert choose({"source": t, "t1": t, "stir": t}) == 2


def test_require_both_planes_and_bound_disagreement():
    t = [{"mae": [2.0, 1.6, 1.2, 0.8, 0.4], "central": True}]
    reject = [{"mae": [0.1, 0.2, 0.25, 0.4, 0.7], "central": True}]
    assert pick({"source": t, "t1": t, "stir": t}) == 0
    assert pick({"source": t, "t1": t, "ax5": reject}) == 0
    assert pick({"source": t, "t1": t, "ax5": t, "stir": t}) == 4
    assert pick({"source": t, "t1": t, "ax5": t, "stir": reject}) == 2
    assert (
        pick({"source": t, "t1": t, "ax5": t + [{"mae": [0, 1, 1, 1, 1], "central": False}]}) == 0
    )


def test_slice_origin_and_rays():
    M = np.eye(4)
    M[:3, 3] = [10, 20, 30]
    c = {"accepted": True, "size": [5, 6], "matrix": M, "series": "a", "slice": 1}
    assert np.array_equal(anchor(["a", 1, 4, 5], [c]), [14, 25, 30])
    with pytest.raises(ValueError):
        anchor(["a", 1, 5, 5], [c])
    a = np.array([[0.0, 0.0], [2.0, 0.0], [2.0, 5.0], [0.0, 5.0], [0.0, 0.0]])
    assert np.array_equal(profile([a], np.array([1.0, 3.0])), [5.0, -1.0])


def test_seams_are_retained_and_separate_small_shells_parked():
    base = ball([0, 0, 0], 10, n=25)
    seam = box(base.points[0] + np.ones(3) * 0.5, 1)
    island = box([20, 30, 40], 1)
    mesh = TriangleMesh(
        np.vstack([base.points, seam.points, island.points]),
        np.vstack(
            [
                base.triangles,
                seam.triangles + len(base.points),
                island.triangles + len(base.points) + 8,
            ]
        ),
    )
    assert len(split(mesh)) == 3
    kept, removed = detach(mesh)
    assert len(removed) == 1 and len(split(kept)) == 2
    assert np.allclose(removed[0].points, island.points)
    assert len(kept.triangles) + len(island.triangles) == len(mesh.triangles)


def test_shared_points_and_distant_vertices():
    p = np.array([[1.0, 0, 0], [1.0, 0, 0], [4, 4, 4]])
    v = shared(p, [(p[0], np.array([0.0, 0, 0.25]), 2)])
    assert np.array_equal(v[0], v[1]) and not v[2].any()
    assert v[0, 2] == 0.25
    m = box([0, 0, 0], 8)
    other = box([0, 0, 1], 8)
    assert np.array_equal(soften(m, other, np.eye(4), [0, 0]).points, m.points)


def test_dark_focus_abstains_on_flat_or_open_feature():
    y, x = np.indices((48, 48))
    mask = np.ones(x.shape, bool)
    spot = np.exp(-((x - 26) ** 2 + (y - 20) ** 2) / 6)
    assert responses(np.ones_like(spot), mask) == []
    (p,) = responses(1.0 - spot, mask)
    np.testing.assert_allclose(np.mean(p, axis=0), [26, 20], atol=0.2)
    mask[:] = False
    assert not responses(1.0 - spot, mask)
    assert not responses(1.0 - np.exp(-((x - 20) ** 2) / 6), ~mask)


def test_candidate_requires_four_acquired_planes():
    row = {
        "hits": {k: [2] for k in ("source", "t1", "ax", "fit")},
        "contrast": [0.12] * 4,
        "signal": [0.4] * 4,
    }
    assert qualified(row)
    assert not qualified(dict(row, contrast=[0.11, 0.11, 0.02, 0.11]))
    row["hits"]["ax"] = []
    assert not qualified(row)
    assert not qualified(dict(row, hits={}))


def test_no_bridge_across_native_slab_gap():
    from types import SimpleNamespace

    view = SimpleNamespace(affine=np.diag([1.0, 1.0, 5.0, 1.0]), spacing=(1, 1, 5), shape=(4, 4, 3))
    a = np.broadcast_to(np.arange(3, dtype=float), view.shape)
    p = np.array([[1.0, 2.0, 1.0], [1.0, 2.0, 2.4], [1.0, 2.0, 4.1], [1.0, 2.0, 15.0]])
    signal, _, ok, _ = query((view, 3.0), (a, a), p)
    assert ok.tolist() == [True, False, True, False]
    assert signal[0] == 0 and signal[2] == 1


def test_limits_leave_ordinary_patches_unmarked():
    p = np.array([[1.0, 1.0, 2.0], [1.0, 30.0, 0.0], [1.0, 50.0, 2.0], [1.0, 80.0, 2.0]])
    cards = [{"series": "source", "matrix": np.eye(4), "size": [99, 99]}] * 5
    limits = Limits(cards, {"spinal_canal": (p, None), "spinal_cord": (p, None)})
    assert not limits.mask("disc", p).any()
    assert limits.mask("sacrum", p).tolist() == [True, True, False, False]
    assert limits.mask("spinal_canal", p).tolist() == [True, True, False, True]


@pytest.mark.parametrize("flags", [[1] * 6, [0] * 6, [1, 1, 0, 1, 0, 1], [1, 0, 1, 1, 0, 0]])
def test_segments_retain_each_edge_once(flags):
    ids = np.arange(len(flags))
    found = []
    for limit, pts, loop in segments(ids, np.array(flags, bool)):
        for a, b in zip(pts, np.roll(pts, -1) if loop else pts[1:]):
            assert b == (a + 1) % len(ids) and limit == bool(flags[a] and flags[b])
            found.append(a)
    assert sorted(found) == list(ids)


def test_missing_or_duplicated_audit_planes_fail(tmp_path):
    from release04 import coverage

    expected = {("ax", 1), ("ax", 2)}
    f = tmp_path / "Coverage.csv"
    for text in ("ax,1\n", "ax,1\nax,1\n", "ax,2\nax,2\nax,1\n"):
        f.write_text("series,slice\n" + text)
        with pytest.raises(ValueError, match="Incomplete"):
            coverage(tmp_path, expected)
    f.write_text("series,slice\nax,2\nax,1\n")
    coverage(tmp_path, expected)


def test_single_review_and_missing_evidence_fail(tmp_path):
    import json

    from release04 import PROOF, reviews

    expected = {("demo", 3)}

    def prepare(index):
        d = tmp_path / f"audit-{index:02}"
        d.mkdir()
        (d / "coverage.csv").write_text("series,slice\ndemo,3\n")
        (d / "input.json").write_text(json.dumps({k: str(index) * 64 for k in PROOF}))
        return d

    (prepare(1) / "AUDIT.md").write_text("First review")
    with pytest.raises(ValueError, match="cycle incomplete"):
        reviews(tmp_path, expected)
    second = prepare(2)
    with pytest.raises(ValueError, match="Missing review"):
        reviews(tmp_path, expected)
    (second / "AUDIT.md").write_text("Second review")
    assert len(reviews(tmp_path, expected)) == 2


def test_short_component_is_not_always_detachable():
    main = box([0.0, 0, 0], 4.0)
    distant = box([0.0, 0, 9], 1.0)
    mesh = TriangleMesh(
        np.vstack([main.points, distant.points]), np.vstack([main.triangles, distant.triangles + 8])
    )
    retained, removed = detach(mesh)
    assert retained is mesh and not removed
