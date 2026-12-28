"""Synthetic checks for the pause, local evidence, geometry and the second read."""

import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).parent))

from first11 import seed, split_volume
from second11 import authorize, choose, evidence, strict_object, validate_review
from witness11 import common_profile, footprints

from trasluz.core.volume import Volume
from trasluz.mesh.surface import TriangleMesh


def sample():
    req = {
        "version": 11,
        "state": "PAUSED_FOR_VISUAL_REVIEW",
        "sheets": {"a": {"samples": [{"parts": ["p"]}]}},
        "targets": ["p"],
    }
    doc = {
        "request": "frozen",
        "views": {"a": "One continuous boundary."},
        "challenge": "A neighbouring edge could dominate.",
        "falsifier": "Inspect a second angle.",
        "parts": {"p": {"action": "keep", "reason": "Insufficient support."}},
    }
    return req, doc


def test_pause_without_reply(tmp_path):
    with pytest.raises(ValueError, match="PAUSED"):
        authorize(tmp_path, sample()[0])


def test_explicit_hold_and_request_binding():
    req, doc = sample()
    validate_review(req, "frozen", doc)
    with pytest.raises(ValueError):
        validate_review(req, "changed", doc)


@pytest.mark.parametrize("change", ["missing", "action", "views", "extra", "unseen", "reason"])
def test_refuse_ambiguous_authority(change):
    req, doc = sample()
    if change == "missing":
        doc["parts"].clear()
    if change == "action":
        doc["parts"]["p"]["action"] = "move"
    if change == "views":
        doc["views"].clear()
    if change == "extra":
        doc["parts"]["p"]["command"] = False
    if change == "unseen":
        req["sheets"]["a"]["samples"].clear()
        doc["parts"]["p"]["action"] = "repeat"
    if change == "reason":
        doc["parts"]["p"]["reason"] = "  "
    with pytest.raises(ValueError):
        validate_review(req, "frozen", doc)


def test_duplicate_json_key():
    with pytest.raises(ValueError):
        json.loads('{"p":"keep","p":"repeat"}', object_pairs_hook=strict_object)


def test_mutually_exclusive_pixel_split():
    v = Volume(np.arange(84).reshape(3, 4, 7), np.diag([0.6, 0.9, 5, 1]))
    a, b = split_volume(v, 0), split_volume(v, 1)
    assert not a.data[:, :, 1::2].any() and not b.data[:, :, ::2].any()
    assert np.array_equal(a.data + b.data, v.data) and np.array_equal(a.affine, v.affine)
    with pytest.raises(ValueError):
        split_volume(v, 2)


def test_collision_of_contrasts_and_directions():
    z = np.array([0.0, 0.0, 1.0])
    x = np.array([1.0, 0.0, 0.0])
    rows = [
        ("a/T1", np.array([0.2, 0.2, 0.2, 0.1, 0.1]), z),
        ("a/T2", np.array([0.3, np.nan, -0.1, 0.1, np.nan]), z),
        ("b/T2", np.array([np.nan, 0.3, np.nan, 0.9, np.nan]), x),
    ]
    target, cross, repeat, bad = evidence(rows)
    np.testing.assert_allclose(target, [0.25, 0.25, 0, 0, 0])
    assert cross.tolist() == [False, True, False, False, False]
    assert repeat.tolist() == [True, False, False, False, False]
    assert bad.tolist() == [False, False, True, True, False]


def test_stack_duplicates_and_axis_reversal_do_not_vote():
    z = np.array([0.0, 0.0, 1.0])
    row = ("a/T1", np.array([0.2]), z)
    t, c, r, _ = evidence([row, (row[0], row[1], -z)])
    assert not c.any() and not r.any() and not t.any()


def test_no_observation_is_missing_not_zero():
    a = np.array([0.2, np.nan])
    assert common_profile(a, a[::-1])["before_mm"] is None
    assert common_profile(a, a)["pairs"] == 1


def test_same_plane_required_and_geometry_precedes_signal():
    v = Volume(np.zeros((60, 60, 5)), np.eye(4))
    p = np.array([[25.0, 25.0, 2.0], [30.0, 30.0, 1.0]])
    n = np.array([[1.0, 0.0, 0.0], [1.0, 0.0, 0.0]])
    ids, a, b = footprints(v, np.eye(4), p, n, p, 0)
    assert ids.tolist() == [0] and np.isnan(a).all() and np.isnan(b).all()
    assert not len(footprints(v, np.eye(4), p, n, p + [0, 0, 1], 0)[0])


def test_mixer_preserves_identical_vertices_and_rejects_swapped_faces():
    p = np.array([[0.0, 0.0, 0.0], [10.0, 0.0, 0.0], [0.0, 14.0, 0.0], [0.0, 0.0, 17.0]])
    f = np.array([[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]])
    m = TriangleMesh(p, f)
    assert np.array_equal(seed(m, m, m)[0].points, p)
    with pytest.raises(ValueError):
        seed(m, TriangleMesh(p, f[::-1]), m)


def test_same_family_repeats_and_depth_regression():
    reg = {"stacks": {i: {"seq": "T1", "orientation": "a"} for i in "ab"}}
    info = {"trials": {"cross": {"mean_mm": 0.01}}}

    def row(v):
        return {"p": {"values": {"v8": [[0, 20]] * 3, "cross": [[a, 20] for a in v]}}}

    rows = {s: row([0.1, 0.2, 0.3]) for s in "ab"}
    assert choose(rows, reg, "p", info)["choice"] == "keep"
    reg["stacks"]["b"]["orientation"] = "b"
    assert choose(rows, reg, "p", info)["choice"] == "cross"
    rows["b"] = row([0.1, -1, -2])
    assert choose(rows, reg, "p", info)["choice"] == "keep"
