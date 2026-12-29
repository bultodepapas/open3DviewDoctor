"""Controls for the separate follow-up. All inputs here are simulations."""

import json
from dataclasses import replace

import numpy as np
import pytest
import ten_blend
import ten_core
import ten_report
import ten_scenes
import ten_trial


def test_blend_only_interpolates_and_never_reads_hidden_pixels():
    ref, others, _, _ = ten_scenes.scene(11001, "twist")
    masked = ten_core.prepare(ten_trial.erase(ref, 4), others, hidden=(4,))
    ordinary = ten_core.prepare(ref, others, hidden=(4,))
    results = ten_blend.candidates(masked)
    a, b, x = (results[m] for m in ("mixture", "tensor", "adaptive"))
    assert np.all(x >= np.minimum(a, b) - 1e-7)
    assert np.all(x <= np.maximum(a, b) + 1e-7)
    np.testing.assert_array_equal(ten_blend.candidates(ordinary)["adaptive"], x)
    flat = replace(masked, pilot=np.ones_like(masked.pilot))
    np.testing.assert_array_equal(ten_blend.combine(flat, a, b), a)
    assert np.any(abs(a - x) > 1e-6) and np.any(abs(b - x) > 1e-6)


@pytest.mark.parametrize("case", ten_scenes.CONTROLS)
def test_blend_control(case):
    ref, others, _, _ = ten_scenes.scene(11002, case)
    p = ten_core.prepare(ref, others)
    result = ten_blend.candidates(p)["adaptive"]
    assert np.isfinite(result).all()
    assert not len(ten_trial.surface(result, p.spacing))


def test_separate_blend_receipt():
    folder = ten_report.FOLDER
    data = ten_blend.report(folder / "blend.csv")
    assert data == json.loads((folder / "blend.json").read_bytes())
    assert len(data["case_order"]) == 14
    assert not set(data["seeds"]).intersection((*ten_trial.TEST, *ten_blend.ten_transfer.SEEDS))
    assert len(data["metrics"]) == 5


def test_followup_audit_and_viewer():
    import io

    import ten_followup
    import ten_local

    ref, others, truth, _ = ten_scenes.scene(11001, "shell")
    earlier = ten_local.withheld(ref.image, ref.thickness, others)
    scores = ten_followup.audit(ref.image, ref.thickness, others)
    for name in ("mixture", "fusion", "tensor"):
        assert scores[name] == earlier[name]
    scores["linear"] = earlier["linear"]
    out = io.StringIO()
    ten_followup.show(
        out, truth.shape, truth.spacing, scores, (truth.data for _ in ten_followup.METHODS)
    )
    page = out.getvalue()
    assert '$("second").value="adaptive"' in page
    assert page.count('id="vol-local-') == len(ten_followup.METHODS)
    assert len(ten_report.NAMES) == 12
    assert ten_followup.sources()
