"""Soft geometric disagreement must never cause an unsupported displacement."""

import json
from pathlib import Path

import compare_consensus as study
import consensus
import fusion
import margins
import numpy as np
from test_cross import prepared


def test_no_fit_intervals_shrink_with_opposition_and_never_exceed_prior():
    args, _, samples, axes = prepared()
    refs, raw, dual, extra, test, _, fixed = args
    model = fusion.Model(refs, raw, dual, extra, test, fixed, samples, axes)
    strong = model.edit("sharp")
    actual = consensus.edit(model, study.RULE)
    assert not (actual.allowed & ~model.prior.support).any()
    np.testing.assert_array_equal(strong.upper[strong.allowed], actual.upper[strong.allowed])
    model.geometric[:] = 0
    previous = model.edit("repeat")
    ok = previous.allowed
    model.auxiliary[ok] = [0.16, 0.1]
    result = consensus.edit(model, study.RULE)
    assert result.allowed.any() and not result.step[fixed].any()
    margins.verify(refs, previous, result.step)
    np.testing.assert_allclose(result.upper, previous.upper / 16)
    model.auxiliary[ok] = [-0.10, 0.1]
    partial = consensus.edit(model, study.RULE)
    np.testing.assert_allclose(partial.upper, previous.upper / 32)
    model.auxiliary[ok] = [-0.14, 0.1]
    assert not consensus.edit(model, study.RULE).allowed.any()


def test_final_gate_and_pilot_kept_separate():
    root = Path(__file__).parent
    assert study.verify(root / "consensus-results") == study.RULE
    rejected = json.loads((root / "consensus-pilot/rejected.json").read_bytes())
    assert rejected["rule"] > consensus.RULES[study.RULE]
    assert not set(study.FRESH) & set(range(rejected["seed_start"], rejected["seed_end"] + 1))


def test_comparison_shows_both_fresh_and_reused_data():
    import fusion_report

    result = fusion_report.payload()["mesh"]
    assert set(result["patch"]) == {"replay", "tiles"}
    assert set(result["consensus"]) == {"replay", "strips"}
    for part in result["consensus"].values():
        assert part["stats"]["mae"]["fifteen"]["after"] < part["stats"]["mae"]["fifteen"]["before"]
        assert part["stats"]["harm"]["repeat"]["ci95_pct"][0] < 0
    assert fusion_report.render() == (fusion_report.FOLDER / "estadisticas.html").read_text()
