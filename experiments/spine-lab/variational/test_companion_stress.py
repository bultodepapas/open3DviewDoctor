"""Check synthetic two-view pairing and scoring without invoking mesh edits."""

import json

import companion_stress as stress
import margin_sweep
import margins
import numpy as np
import pytest
from elastic import Evidence, agree


def test_scores_use_intersection_after_vetoes():
    readers = {
        "12": (Evidence(np.array([0.5, 0.8, 0.6, 0.0]), np.ones(4)), np.array([0, 0, 1, 1], bool)),
        "13": (
            Evidence(np.array([0.1, 0.0, -0.2, 1.2]), np.array([1, 0, 1, 1])),
            np.array([0, 0, 0, 1], bool),
        ),
    }
    result = stress._summary(readers, np.zeros(4))
    assert result["paired"] == 1
    assert result["12"] == {"pooled": 4, "accepted": 2, "wrong": 1, "mae": 0.65, "paired_mae": 0.5}
    assert result["13"] == {
        "pooled": 3,
        "accepted": 2,
        "wrong": 0,
        "mae": pytest.approx(0.15),
        "paired_mae": 0.1,
    }
    ramp = stress._summary(readers, None)
    assert ramp["13"]["accepted"] == 2
    assert all(ramp["13"][field] is None for field in ("wrong", "mae", "paired_mae"))


def test_replay_matches_original_reader_and_adds_close_rivals():
    # Run a small instance of the independent original sweep to catch changes
    # in random draw order, sampling, sign, shared noise or either view's veto.
    n = 16
    rng = np.random.default_rng(5031)
    truth = rng.uniform(-0.8, 0.8, n)
    original = [dict(margin_sweep.stack(n, rng, truth, v)) for v in range(2)]
    report = stress.run("standard", seeds=(5031,), n=n)
    assert json.loads(json.dumps(report, allow_nan=False)) == report
    assert report["count"] == n and report["method"] == "standard"
    cases = report["seeds"]["5031"]
    assert cases.keys() == original[0].keys() | {"rival-0.6", "rival+0.6"}
    for case in original[0]:
        raw = np.stack([s[case][0] for s in original])
        dual = np.stack([s[case][1] for s in original])
        pooled = agree(margins.evidence(raw, "shrink")[0])
        accepted = (pooled.weight > 0) & ~dual.any(0)
        old = cases[case]["12"]
        assert old["pooled"] == (pooled.weight > 0).sum()
        assert old["accepted"] == accepted.sum()
        if case != "ramp" and accepted.any():
            error = np.abs(pooled.shift[accepted] - truth[accepted])
            assert old["mae"] == pytest.approx(error.mean(), abs=1e-12)
            assert old["wrong"] == (error > 0.5).sum()
        else:
            assert old["mae"] is None
    for key in ("12", "13"):
        assert cases["clean"][key]["accepted"] == n
        assert cases["invert"][key] == pytest.approx(cases["clean"][key], abs=1e-10)
        assert cases["ramp"][key]["wrong"] is None
        assert cases["ramp"][key]["paired_mae"] is None
