"""Offline report checks on invented trial rows and, when complete, verified receipts."""

import json
import math
from statistics import mean

import fusion_report as report
import pytest


def _volume():
    rows = []
    for seed in (103, 104):
        for i, case in enumerate(report.VOLUME):
            for j, method in enumerate(report.VOLUMES):
                value = (1 + i) / 100 + (j / 1000 if seed == 103 else -j / 500)
                scores = dict.fromkeys(report.weave_trial.METRICS, value)
                rows.append({"seed": seed, "case": case, "method": method, **scores})
    return {"rows": rows, "seeds": [103, 104]}


def _sites():
    rows = []
    for seed in (103, 104):
        for case in (*report.SITES, "blank", "noise"):
            for method in report.READERS:
                target = case in report.SITES
                n, k = ((3, 1) if seed == 103 else (4, 3)) if target else (0, 0)
                rows.append(
                    {
                        "seed": seed,
                        "case": case,
                        "method": method,
                        "accepted": n,
                        "common": k,
                        "mae": (0.2 if seed == 103 else 0.35) if n else None,
                        "paired_mae": (0.1 if seed == 103 else 0.3) if k else None,
                        "wrong": 1 if target else None,
                        "within": n - 1 if target and method != "linear" else None,
                    }
                )
    return {"rows": rows, "seeds": [103, 104], "count": 5}


def test_volume_uses_paired_seeds_and_keeps_losses():
    raw = _volume()
    volume = report._volume(raw)
    for key, metric in volume["metrics"].items():
        stats = metric["stats"]["weave"]
        assert (stats["n"], stats["wins"], stats["losses"]) == (2, 1, 1)
        assert stats["ci95_pct"][0] < 0 < stats["ci95_pct"][1]
        assert metric["values"][-1][0] == pytest.approx(
            mean(r[key] for r in raw["rows"] if r["method"] == "fusion")
        )
    raw["rows"][0]["edge_mae"] = math.nan
    with pytest.raises(ValueError, match="Invalid absolute error"):
        report._volume(raw)


def test_sites_use_separate_denominators():
    result = report._sites(_sites())
    assert result["pools"][0][0]["within"] is None
    all_sites, first_case, *_ = result["pools"][-1]
    assert all_sites["common"] == 4 * len(report.SITES)
    assert all_sites["accepted"] == 7 * len(report.SITES)
    assert all_sites["mae"] == pytest.approx(2 / 7)
    assert first_case["paired_mae"] == pytest.approx(0.25)
    assert (first_case["within"], first_case["wrong"]) == (5, 2)
    assert result["controls"]["blank"] == [0] * 4


def test_unpaired_missing_or_impossible_sites_are_rejected():
    raw = _sites()
    rows = raw["rows"]
    for changed in [rows[:-1], rows + rows[:1]]:
        with pytest.raises(ValueError, match="Incomplete"):
            report._sites({**raw, "rows": changed})
    rows[0].update(common=0, paired_mae=None)
    with pytest.raises(ValueError, match="Unmatched"):
        report._sites(raw)
    rows[0].update(common=1, paired_mae=0.9)
    with pytest.raises(ValueError, match="exceeds"):
        report._sites(raw)
    rows[0]["paired_mae"] = 0.1
    rows[-1]["mae"] = 0.0
    with pytest.raises(ValueError, match="without a target"):
        report._sites(raw)


def test_render_has_embedded_results_only(monkeypatch):
    sample = {"volume": report._volume(_volume()), "sites": report._sites(_sites())}
    monkeypatch.setattr(report, "payload", lambda: sample)
    html = report.render()
    assert "/*TRIAL*/" not in html and "https://" not in html
    assert "default-src 'none'" in html and "Δ vs Repeat 15" in html
    data, _ = json.JSONDecoder().raw_decode(html.split("const trial=", 1)[1])
    assert data == sample


def test_unverified_results_never_render(monkeypatch, tmp_path):
    import fusion_bench

    monkeypatch.setattr(report, "FOLDER", tmp_path)
    for filename in ("volume.json", "sites.json"):
        (tmp_path / filename).write_text("{}")
    (tmp_path / "bench.json").write_text("{}")
    with pytest.raises(ValueError, match="Changed interpolation"):
        report.render()
    monkeypatch.setattr(fusion_bench, "verify", lambda folder: (_volume(), _sites()))
    with pytest.raises(FileNotFoundError, match="development.csv"):
        report.render()


@pytest.mark.skipif(
    not any((report.FOLDER / file).exists() for file in ("validation.json", "estadisticas.html")),
    reason="Awaiting synthetic receipts",
)
def test_verified_report_matches_receipts():
    html = report.render()
    data, _ = json.JSONDecoder().raw_decode(html.split("const trial=", 1)[1])
    proof = json.loads((report.FOLDER / "validation.json").read_bytes())
    mesh = data["mesh"]
    assert list(mesh["methods"]) == [*report.SURFACES, proof["method"]]
    assert {"saddle", "artifact"} <= mesh["cases"].keys()
    assert mesh["controls"][-1] == 0
    for key, stats in proof["stats"].items():
        reference = "repeat" if key == "harm" else "fifteen"
        assert mesh["metrics"][key]["stats"][reference] == stats
    for name in ("volume", "sites"):
        raw = json.loads((report.FOLDER / f"{name}.json").read_bytes())
        for i, method in enumerate(data[name]["methods"]):
            rows = [
                r for r in raw["rows"] if r["method"] == method and r["case"] in data[name]["cases"]
            ]
            for key, metric in data[name]["metrics"].items():
                if name == "volume":
                    expected = mean(r[key] for r in rows)
                else:
                    n = "common" if key == "paired_mae" else "accepted"
                    total = sum(r[n] for r in rows)
                    expected = sum(r[n] * r[key] for r in rows if r[n]) / total if total else None
                assert metric["values"][i][0] == pytest.approx(expected)
