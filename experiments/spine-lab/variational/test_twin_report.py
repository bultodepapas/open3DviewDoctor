"""Check the offline synthetic comparison and its separate stress table."""

import json

import compare_twin as trial
import numpy as np
import pytest
import twin_report as report


def test_report_embeds_six_measures_and_all_seed_groups():
    html = report.render()
    assert "/*TRIAL*/" not in html
    data, _ = json.JSONDecoder().raw_decode(html.split("const trial=", 1)[1])
    assert tuple(data["arms"]) == trial.arms(data["method"])
    assert data["labels"][-2:] == [report.LABELS[c] for c in ("sheet", "twin")]
    assert data["controls"] == len(trial.NULL) * len(trial.TEST)
    assert data["active"][-1] == 0
    assert tuple(data["metrics"]) == trial.KEYS
    for key, metric in data["metrics"].items():
        assert metric["reference"] == ("repeat" if key == "harm" else "thirteen")
        values = np.array(metric["values"])
        assert values.shape == (4, len(trial.SIGNAL), len(trial.TEST))
        np.testing.assert_allclose(values.mean(axis=(1, 2)), metric["means"])
    assert set(data["profiles"]) == {"replay", "fresh", "challenge"}
    assert data["stress"] == json.loads((report.FOLDER / "stress.json").read_bytes())


def test_reject_changed_estimates_and_targets_on_controls():
    row = {"pooled": 5, "accepted": 3, "wrong": 1, "mae": 0.25, "paired_mae": 0.1}
    kept = dict(row, accepted=2, wrong=0, mae=0.1)
    result = {"paired": 2, "13": row, "14": kept}
    report._check_sites(result, 5, False)
    with pytest.raises(ValueError, match="Control"):
        report._check_sites(result, 5, True)
    with pytest.raises(ValueError, match="Inconsistent"):
        report._check_sites({**result, "14": dict(kept, mae=0.12)}, 5, False)
    with pytest.raises(ValueError, match="Inconsistent"):
        report._check_sites({**result, "13": dict(row, wrong=2)}, 5, False)
    with pytest.raises(ValueError, match="counts"):
        report._check_sites({**result, "paired": 3}, 5, False)
