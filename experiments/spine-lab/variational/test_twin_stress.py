"""Check paired scoring, the previous reader's replay and placement of the new veto."""

import json

import companion
import companion_stress
import numpy as np
import pytest
import twin
import twin_fit
import twin_stress as stress
from elastic import Evidence


def test_misses_condition_on_acceptance_and_control_has_no_error():
    pooled = Evidence(np.array([-0.5, 0.8, -0.9, 0.1, 0]), np.array([1, 1, 1, 1, 0]))
    accepted = np.array([1, 1, 0, 1, 0], bool)
    veto = np.array([0, 1, 0, 0, 0], bool)
    result = stress._summary(pooled, accepted, veto, np.zeros(5))
    assert result["paired"] == 2
    assert result["13"] == {
        "pooled": 4,
        "accepted": 3,
        "wrong": 1,
        "mae": pytest.approx(1.4 / 3),
        "paired_mae": 0.3,
    }
    assert result["14"] == {
        "pooled": 4,
        "accepted": 2,
        "wrong": 0,
        "mae": 0.3,
        "paired_mae": 0.3,
    }
    control = stress._summary(pooled, accepted, veto, None)
    assert control["paired"] == 2
    for reader in ("13", "14"):
        assert all(control[reader][field] is None for field in ("wrong", "mae", "paired_mae"))
    empty = stress._summary(pooled, accepted, accepted, np.zeros(5))
    assert empty["paired"] == empty["14"]["wrong"] == 0
    assert empty["14"]["mae"] is empty["13"]["paired_mae"] is None


def test_both_views_inspect_only_the_previous_readers_accepted_sites(monkeypatch):
    n = 32
    _, views, _ = next(case for case in stress._original(812, n) if case[0] == "snr5")
    old, blocked = companion_stress._read(views, companion.RULES["smooth"])["13"]
    eligible = (old.weight > 0) & ~blocked
    assert 0 < eligible.sum() < n
    seen = []

    def inspect(slab, points, normal, curvature, extra, use):
        np.testing.assert_array_equal(use, eligible)
        np.testing.assert_array_equal(curvature, np.zeros(n))
        seen.append(slab)
        return np.full((n, twin_fit.FEATURES), len(seen))

    def lock(test, mask, method):
        assert method == "toy"
        np.testing.assert_array_equal(test[:, 0, 0], [1, 2])
        np.testing.assert_array_equal(mask, np.stack([eligible, eligible]))
        return np.arange(n) % 2 == 0

    monkeypatch.setattr(twin_fit, "inspect", inspect)
    monkeypatch.setattr(twin, "lock", lock)
    pooled, accepted, veto = stress._read(views, "toy")
    assert len(seen) == 2 and all(v[0] is s for v, s in zip(views, seen, strict=True))
    np.testing.assert_array_equal(pooled.shift, old.shift)
    np.testing.assert_array_equal(accepted, eligible)
    np.testing.assert_array_equal(veto, np.arange(n) % 2 == 0)


def test_toy_replay_matches_reader_13_and_keeps_cohorts_separate():
    n = 12
    seeds = {"replay": (439,), "fresh": (441,), "challenge": (443,)}
    method = next(iter(twin.RULES))
    report = stress.run(method, cohorts=seeds, n=n)
    assert json.loads(json.dumps(report, allow_nan=False)) == report
    assert report["method"] == method and report["count"] == n
    cohorts = report["cohorts"]
    assert cohorts.keys() == seeds.keys()
    assert all(set(cohorts[key]) == set(map(str, values)) for key, values in seeds.items())
    replay = cohorts["replay"]["439"]
    original = companion_stress.run("smooth", seeds=(439,), n=n)["seeds"]["439"]
    assert replay.keys() == original.keys() == cohorts["fresh"]["441"].keys()
    for case, score in replay.items():
        # The paired subset in the earlier run compared 12 and 13.
        for key in ("pooled", "accepted", "wrong", "mae"):
            assert score["13"][key] == original[case]["13"][key]

    challenge = cohorts["challenge"]["443"]
    assert set(challenge) == {"single", "soft", "low", "layer", "echo", "blank"}
    for group in cohorts.values():
        for cases in group.values():
            for case, score in cases.items():
                old, new = score["13"], score["14"]
                assert old["pooled"] == new["pooled"]
                assert score["paired"] == new["accepted"] <= old["accepted"] <= old["pooled"]
                assert old["paired_mae"] == new["paired_mae"] == new["mae"]
                if case in ("blank", "ramp"):
                    assert old["wrong"] is new["wrong"] is old["mae"] is new["mae"] is None
                else:
                    assert 0 <= new["wrong"] <= old["wrong"] <= old["accepted"]
