"""Offline synthetic report checks, including unequal sampling and missing targets."""

import json
from statistics import mean

import cross_report as report
import pytest


def test_unequal_site_counts_and_empty_subsets():
    rows = [
        {"accepted": 3, "mae": 0.3, "common": 1, "paired_mae": 0.2, "within": 2, "wrong": 1},
        {"accepted": 1, "mae": 0.1, "common": 0, "paired_mae": None, "within": 1, "wrong": 0},
        {"accepted": 0, "mae": None, "common": 0, "paired_mae": None, "within": 0, "wrong": 0},
    ]
    result = report._pool(rows, 5)
    assert result["mae"] == pytest.approx(0.25)
    assert result["paired_mae"] == 0.2
    assert result["within"] == 3
    assert result["wrong"] == 1
    assert result["total"] == 15
    empty = report._pool(rows[-1:], 5)
    assert empty["mae"] is empty["paired_mae"] is empty["within"] is None


def test_missing_duplicate_and_corrupted_results():
    data = json.loads((report.FOLDER / "hidden.json").read_bytes())
    for changed in [data["rows"][:-1], data["rows"] + data["rows"][:1]]:
        with pytest.raises(ValueError, match="Incomplete"):
            report._hidden({**data, "rows": changed})
    control = next(r for r in data["rows"] if r["case"] == "blank")
    control["mae"] = 0.0
    with pytest.raises(ValueError, match="without a target"):
        report._hidden(data)
    control["mae"] = None
    sample = next(r for r in data["rows"] if r["accepted"] > r["common"] > 1)
    sample["common"] -= 1
    with pytest.raises(ValueError, match="Unmatched"):
        report._hidden(data)


def test_report_matches_synthetic_tables():
    rendered = report.render()
    assert "/*TRIAL*/" not in rendered
    data, _ = json.JSONDecoder().raw_decode(rendered.split("const trial=", 1)[1])
    full = json.loads((report.FOLDER / "weave.json").read_bytes())
    for key, metric in data["weave"]["metrics"].items():
        for m, values in zip(data["weave"]["methods"], metric["values"], strict=True):
            assert values[0] == pytest.approx(
                mean(r[key] for r in full["rows"] if r["method"] == m)
            )
    sites = data["hidden"]
    assert len({group[0]["common"] for group in sites["pools"]}) == 1
    for group in sites["pools"]:
        assert group[0]["accepted"] == sum(r["accepted"] for r in group[1:])
        assert group[0]["total"] == sites["count"] * len(sites["seeds"]) * len(sites["cases"])
    mesh = data["mesh"]
    if (report.FOLDER / "validation.json").exists():
        proof = json.loads((report.FOLDER / "validation.json").read_bytes())
        assert mesh["controls"][-1] == 0
        assert list(mesh["methods"])[-1] == proof["method"]
        assert set(mesh["metrics"]) == set(proof["stats"])
        for k, summary in proof["stats"].items():
            ref = "repeat" if k == "harm" else "fourteen"
            assert mesh["metrics"][k]["stats"][ref] == summary
    else:
        assert mesh is None
