"""Invented predictions only. No calibration or test scenes are generated."""

import json

import cross_calibration as study
import numpy as np
import pytest


def test_scale_never_changes_gp_acceptance():
    predictions = [
        ("linear", np.array([0.2, np.nan, 0.4, 2.0]), None, np.array([True, False, True, True])),
        ("cross", np.array([0.5, 0.1, np.nan, 2.0]), None, np.array([True, True, False, True])),
        (
            "kriging",
            np.array([0.1, -0.4, 1.0, np.nan]),
            np.full(4, 0.1),
            np.array([True, True, True, False]),
        ),
    ]
    sample = study.intervals(predictions, np.zeros(4))
    error, sigma, scale, fallback = sample
    np.testing.assert_allclose(error, [0.1, 0.4, 1.0])
    np.testing.assert_allclose(sigma, 0.1)
    np.testing.assert_allclose(scale, np.hypot(0.1, [0.3, 0.75, 0.75]))
    assert fallback == 2
    row = study._row(1, "example", sample, 1.0)
    assert row["raw_width"] == pytest.approx(0.196)
    assert row["calibrated_width"] == pytest.approx(scale.mean())
    assert (row["accepted"], row["raw_within"], row["calibrated_within"]) == (3, 1, 2)


def sample(n):
    return np.arange(n, 0, -1), np.ones(n), np.full(n, 2.0), 0


@pytest.mark.parametrize("n,rank", [(1, 1), (9, 9), (10, 9), (11, 10), (128, 116)])
def test_ninetieth_order_statistic_and_inclusive_boundary(n, rank):
    cases = {"slope": sample(0), "curve": sample(n), "other": sample(1)}
    multiplier = study.score(cases)
    assert multiplier == rank / 2
    row = study._row(1, "curve", cases["curve"], multiplier)
    assert row["calibrated_within"] == rank
    empty = study._row(1, "slope", cases["slope"], multiplier)
    assert empty["raw_width"] is empty["calibrated_width"] is None


def test_freezes_at_maximum_without_using_test_scores(monkeypatch):
    class Pool:
        def __init__(self, max_workers):
            assert max_workers == 2

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def map(self, fn, seeds):
            return ({"synthetic": sample(seed)} for seed in seeds)

    monkeypatch.setattr(study, "CALIBRATION", tuple(range(1, 13)))
    monkeypatch.setattr(study, "TEST", (20,))
    monkeypatch.setattr(study, "ProcessPoolExecutor", Pool)
    result = study.run()
    json.dumps(result, allow_nan=False)
    assert result["bound"] == 12 / 13
    assert result["multiplier"] == max(result["scores"]) == 11 / 2
    assert result["rows"][0]["calibrated_within"] == 11
