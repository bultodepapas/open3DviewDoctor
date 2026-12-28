"""Synthetic checks for paired rim scoring and the separate signal control."""

import sys
from pathlib import Path

import numpy as np
import pytest

from trasluz.simulate.shapes import box

sys.path.insert(0, str(Path(__file__).resolve().parent))
from outlines import SEARCH, SHIFTS, flank

# isort: split
from assemble import choose
from compare_signal import NAMES, common, held_core
from edition3 import template03
from rim_pairs import observations
from section import slice_field


def test_flank_keeps_dark_tissue_and_rejects_reverse_edge():
    forward = np.where(SEARCH >= 1.6, 0.8, 0.1)[None, :]
    assert abs(SHIFTS[flank(forward)[0].argmax()] - 1.6) <= 0.5
    assert not flank(1 - forward).any()
    assert not flank(forward * 0).any()


def test_common_external_pixels_penalise_too_small_and_too_large():
    x, y = np.indices((100, 100))
    radius = np.hypot(x - 50, y - 50)
    cover = {
        k: (radius < v).astype("f") for k, v in [("prior", 22), ("correct", 25), ("too_big", 29)]
    }
    image = 0.9 - 0.8 * cover["correct"]
    r = observations(image, cover, np.array([0.4, 0.4]))
    assert r["mae"]["correct"] < 1e-4
    assert r["mae"]["prior"] > 0.05 and r["mae"]["too_big"] > 0.05
    assert (
        r["count"] == observations(image, {"prior": cover["prior"]}, np.array([0.4, 0.4]))["count"]
    )
    assert observations(np.ones_like(image), cover, np.ones(2)) is None


def test_agreement_requires_both_parities_and_both_contrast_families():
    a = {"pairs": 7, "mean": {"short": 0.9, "rim": 1.5, "broad": 0.5, "prior": 1.0}}
    t = {"mean": {"short": 0.8, "rim": 0.9, "broad": 0.8, "prior": 1.0}}
    rows = dict.fromkeys(("source", "cross", "t1", "stir"), t)
    assert choose([a, a], rows) == "rim"
    assert choose([a, t | {"pairs": 7}], rows) == "prior"
    assert choose([a, a], {"source": t, "cross": t}) == "prior"
    assert choose([a, a], rows | {"t1": a}) == "prior"


def test_interior_weights_live_on_the_real_cut():
    mesh = box([0, 0, 0], [20, 27, 7])
    (centre, y, z, step), field = slice_field(mesh)
    assert centre == pytest.approx(0.0)
    assert field.max() > 0.85 and field.min() == 0
    assert y < 0 and z < 0 and step > 0
    assert field.shape[0] < field.shape[1]


def test_control_conserves_weight_and_only_spends_available_disc_support():
    rim = NAMES.index("rim")
    old = np.zeros((3, len(NAMES)))
    old[:, -1] = [0.4, 0.9, 0.0]
    cand = np.zeros_like(old)
    cand[:, 0] = 0.1
    cand[:, -1] = [0.8, 0.7, 0.3]
    controlled = held_core(old, cand)
    np.testing.assert_allclose(controlled.sum(1), cand.sum(1))
    np.testing.assert_allclose(controlled[:, 0], cand[:, 0])
    np.testing.assert_allclose(controlled[:, -1], [0.4, 0.7, 0])
    np.testing.assert_allclose(controlled[:, rim], [0.4, 0, 0.3])


def test_common_pixels_use_matching_indices_and_owners():
    a = np.array([1, 5, 7]), np.ones((3, 2)), np.array([2, 2, 2])
    b = np.array([0, 1, 7]), np.ones((3, 2)), np.array([2, 1, 2])
    r = common(a, b, np.arange(8))
    assert (r["lost"], r["added"]) == (1, 1)
    assert sorted(v["n"] for v in r["regions"].values()) == [1, 2]
    assert r["regions"]["all"]["mae"] == [3.0, 3.0, 3.0]


def test_template_labels_prior_and_scale_together():
    p = Path(__file__).resolve().parents[1] / "gold" / "compare02.html"
    s = template03(p.read_text())
    assert "GOLD 01" not in s and "GOLD 03" in s and "≥2,6 mm" in s
    assert "])/1.30)" in s and 'id="rim"' in s
    with pytest.raises(ValueError):
        template03("<html></html>")
