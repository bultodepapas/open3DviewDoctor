"""Adversarial and synthetic controls for alternating native planes and paired mesh edits."""

import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from trasluz.core.volume import Volume
from trasluz.mesh import TriangleMesh

sys.path.insert(0, str(Path(__file__).resolve().parent))
import observations
import recheck
from finish02 import aggregate
from paired02 import select
from rescan import PARITY, SERIES, SHIFTS, support


def test_complement_is_invisible_to_field():
    rng = np.random.default_rng(3)
    img = rng.uniform(0, 1, (56, 62, 4))
    affine = np.diag([0.5, 0.5, 4.0, 1.0])
    q = np.array([[11.0, 14.0, 0.0], [11.0, 14.0, 4.0], [11.0, 14.0, 8.0], [11.0, 14.0, 1.99]])
    n = np.broadcast_to([1.0, 0, 0], q.shape)
    a, w = support(Volume(img, affine), 4.0, 0, q, n)
    img[:, :, 1::2] = 9000
    b, w2 = support(Volume(img, affine), 4.0, 0, q, n)
    np.testing.assert_array_equal(a, b)
    np.testing.assert_array_equal(w, w2)
    assert np.count_nonzero(w) == 2 and w[1] == w[3] == 0
    assert SHIFTS[6] == 0 and set(PARITY) == set(SERIES)


def test_splits_pair_by_one_based_slice(monkeypatch):
    def fake(view, mesh, pose, half):
        return {half + 1: SimpleNamespace(net=0.2), mesh: SimpleNamespace(net=3)}

    monkeypatch.setattr(recheck, "read_slices", fake)
    for audit in (False, True):
        report = recheck.split_score({"prior": 10, "next": 12}, {"source": (None, None)}, audit)
        assert report["mean"] == {"prior": 20, "next": 20}
        assert report["series"]["source"]["common"] == [1 + int(audit)]


def trial(gain, other=0, pairs=10):
    result = {"prior": 10, "blend": 10 + gain, "first": 10 + other}
    return {"pairs": pairs, "mean": result, "series": {k: {"means": result} for k in ("a", "b")}}


@pytest.mark.parametrize(
    ("a", "b", "decision"),
    [
        (trial(1), trial(1), "blend"),
        (trial(4), trial(-1), "prior"),
        (trial(1, 1), trial(1, 1), "blend"),
        (trial(1, 3), trial(1, 3), "first"),
        (trial(1), trial(1, pairs=4), "prior"),
        (trial(0.02), trial(1), "prior"),
    ],
)
def test_require_both_halves(a, b, decision):
    assert select(a, b) == select(b, a) == decision


def test_disjoint_consensus():
    d = aggregate(
        {
            "0": {"prior": {1: 1, 2: 0}, "next": {2: 0, 3: 1}},
            "0.25": {"prior": {1: 0}, "next": {2: 1}},
        }
    )
    assert d["common"] == [] and d["means"] == {}


def test_joint_depth_scores_share_pairs():
    v = {"prior": {1: 2, 2: 5}, "next": {2: 8, 3: 6}}
    d = aggregate({"0": v, "-0.25": v})
    assert d["common"] == [2] and d["means"]["0"] == {"prior": 5, "next": 8}


def test_damp_local_conflict(monkeypatch):
    base = TriangleMesh(
        np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [6, 0, 0], [7, 0, 0], [6, 1, 0]], float),
        np.array([[0, 1, 2], [3, 4, 5]]),
    )
    moved = TriangleMesh(base.points + [0, 0, 0.2], base.triangles)

    def inspect(mesh, tolerance_mm=0.01):
        return np.array([[0, 0]]) if mesh.points[0, 2] > 0.01 else np.empty((0, 2), int)

    monkeypatch.setattr(recheck, "self_crossings", inspect)
    result, record = recheck.protect(moved, base)
    assert len(record) == 1
    np.testing.assert_allclose(result.points[:3], base.points[:3])
    np.testing.assert_allclose(result.points[3:], moved.points[3:])


@pytest.mark.parametrize(
    ("allowed", "expected"),
    [
        ({0.2, 0.4}, None),
        ({0.3}, None),
        ({0.2, 0.3}, 0.3),
        ({0.2, 0.3, 0.5}, 0.3),
        ({0.3, 0.4, 0.5}, 0.5),
    ],
)
def test_contiguous_signal_support(monkeypatch, allowed, expected):
    def fake(*args):
        return {"fraction": args[-1]} if args[-1] in allowed else None

    monkeypatch.setattr(observations, "section", fake)
    result = observations.persistent(None, None, None, None, None)
    assert (result and result["fraction"]) == expected
