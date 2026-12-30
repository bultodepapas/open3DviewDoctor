"""Synthetic checks for paths, native-plane matches and the offline export."""

import base64
import hashlib
import io
import json
from pathlib import Path

import nerve_demo
import nerve_local
import nerve_path
import nerve_phantom
import nerve_trial
import nerve_view
import numpy as np
import pytest
from PIL import Image

HERE = Path(__file__).resolve().parent


def test_unresolved_basins_and_inconsistent_motion_leave_prior_intact():
    for case, reason in (("merged", "broad_profile"), ("blurred_pair", "direction_conflict")):
        prior, _, sample, clear = nerve_phantom.scene(52, case)
        older, _ = nerve_path.refine(prior, sample, clear, profile=False)
        assert not np.array_equal(older, prior)
        frozen = prior.copy()
        prior.flags.writeable = False
        proposal, audit = nerve_path.refine(prior, sample, clear)
        assert audit["reason"] == reason and not audit["stations"]
        np.testing.assert_array_equal(frozen, proposal)


def test_no_endpoint_signal_or_clearance():
    prior, _, sample, clear = nerve_phantom.scene(54, "signal")
    proposal, audit = nerve_path.refine(prior, sample, lambda x: clear(x) * 0)
    assert audit["reason"] == "blocked"
    np.testing.assert_array_equal(proposal, prior)
    proposal, _ = nerve_path.refine(
        prior, lambda x: np.where(x[..., 0] < -7, np.nan, sample(x)), clear
    )
    np.testing.assert_array_equal(proposal, prior)


def test_profiles_receipt_and_paired_holdouts():
    receipt = json.loads((HERE / "support-results/profiles.json").read_text())
    assert receipt["seeds"] == [min(nerve_trial.SEEDS), max(nerve_trial.SEEDS)]
    assert not set(nerve_trial.SEEDS).intersection(nerve_phantom.HOLDOUT)
    for name, digest in receipt["code_sha256"].items():
        assert hashlib.sha256((HERE / name).read_bytes()).hexdigest() == digest
    for case in ("signal", "merged", "blurred_pair"):
        rows = [nerve_phantom.score(s, case, nerve_path.refine) for s in nerve_trial.SEEDS]
        total = receipt["cases"][case]["combined"]
        assert total["refined"] == pytest.approx(np.mean([r["refined"] for r in rows]))
        assert sum(r["refined"] > r["prior"] + 1e-9 for r in rows) == total["worse"]
        assert sum(r["max_move"] <= 1e-9 for r in rows) == total["unchanged"]
        assert all(r["rejected"] is None for r in rows)


def test_duplicate_crossing_and_individual_pair_losses():
    def hit(series, card, index, x):
        return {
            "series": series,
            "card": card,
            "index": index,
            "xyz": [x, 0, 0],
            "oblique": False,
            "brighter": 12,
            "contrast": 0.12,
        }

    hits = [
        hit("source", 2, 20, 0),
        hit("t1", 1, 11, 0.1),
        hit("t1", 1, 10, 0.3),
        hit("source", 3, 30, 0.5),
        hit("t1", 4, 40, 4),
        dict(hit("t1", 5, 1, 0), oblique=True),
    ]
    assert nerve_path.matches(hits) == [[1, 2, 11, 20]]
    before = {"gains": [0.1, 0.18], "support": 0.28, "pairs": [[1, 2, 11, 20], [4, 5, 40, 50]]}
    stronger = dict(before, gains=[0.16, 0.18], support=0.34)
    assert nerve_local.preserves(before, stronger)
    assert not nerve_local.preserves(before, dict(stronger, gains=[0.2, 0.14]))
    assert not nerve_local.preserves(before, dict(stronger, pairs=[[1, 2, 11, 20], [4, 6, 40, 50]]))


def test_native_crops_and_changed_evidence():
    prior, _, sample, _ = nerve_phantom.scene(54, "signal")
    _, line = nerve_local.tube(prior)
    review = nerve_demo.AlternatingPlanes(sample, 0)
    hits = [h for k in ("t1", "source") for h in review.audit(k, line)]
    pairs = nerve_path.matches(hits)
    row = {
        "displayed": True,
        "reason": "prior",
        "pairs": pairs,
        "before": {"pairs": pairs, "hits": hits},
    }
    actual = nerve_view.samples(review, line, row, span=100)
    assert len(actual) == len(pairs) > 1
    for pair in actual:
        for key, item in zip(("t1", "source"), pair, strict=True):
            pixels = np.array(Image.open(io.BytesIO(base64.b64decode(item["pic"]))))
            original = review.views[key][0].image.data[:, :, item["slice"] - 1]
            np.testing.assert_array_equal(
                pixels, np.clip(original.T * (255 / 0.82), 0, 255).astype("u1")
            )
            p = np.array([*(np.array(item["uv"]) - 0.5), item["slice"] - 1, 1])
            np.testing.assert_allclose((review.first[key] @ p)[:3], item["xyz"], atol=1e-10)
    with pytest.raises(ValueError, match="Mismatched pair"):
        nerve_view.samples(review, line, dict(row, pairs=pairs[1:]))
    with pytest.raises(ValueError, match="disagrees"):
        nerve_view.samples(review, line + [0, 0, 0.04], row)
    with pytest.raises(ValueError, match="displayed"):
        nerve_view.samples(review, line, dict(row, displayed=False))


def test_inline_data_safe_and_demo_checked():
    data = nerve_demo.demo()
    assert data["synthetic"] and all(row["pairs"] for row in data["paths"].values())
    assert data["parts"].keys() - data["paths"].keys() == {"muscle", "organ", "sheet", "tendon"}
    html = nerve_view.render(dict(data, test="</script><b>"))
    assert "</script><b>" not in html and "%%" not in html
    assert "default-src 'none'" in html and "script src=" not in html
