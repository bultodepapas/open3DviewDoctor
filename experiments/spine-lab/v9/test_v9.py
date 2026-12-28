"""Synthetic checks for bounded fitting, candidate selection and post-freeze comparison."""

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from compare9 import decision, ranking
from fit9 import (
    LIMIT,
    MAX_VOLUME,
    MIN_AREA,
    TARGETS,
    clearance,
    constrain,
    guidance,
    hc,
    observations,
    taper,
)
from slabs9 import shared
from web9 import html9, script9

from trasluz.simulate.shapes import ball


def test_clearance_and_band():
    t = taper(np.linspace(0, 3, 31))
    assert t[0] == 0 and t[-1] == 1 and np.all(np.diff(t) >= 0)
    parts = {"a": ball([0, 0, 0], 2, n=10), "b": ball([4.3, 0, 0], 2, n=10)}
    d = clearance("a", parts)
    assert d.min() == pytest.approx(0.3)
    assert taper(d).min() == 0 and taper(d).max() == 1


def test_conflicting_evidence_is_pinned():
    f = np.array([[np.nan, 0.8, 0.1, -0.1, 0.05], [np.nan, np.nan, 0.2, 0.1, 0.8]])
    target, w, stop = observations(f, np.arange(5).clip(max=2) + [0, 0, 0, 0, 1])
    np.testing.assert_allclose(target, [0, 0.8, 0.15, 0, 0])
    np.testing.assert_allclose(w, [0, 0.38, 1, 0, 0])
    assert stop.tolist() == [False, False, False, True, True]


def test_empty_context_and_guard():
    m = ball([0, 0, 0], 10, n=12)
    fields = np.zeros((4, len(m.points)))
    fields[3] = 5
    normals, mask, _ = guidance(m, fields)
    assert not np.any(mask)
    assert np.isfinite(hc(m)).all()
    mask[:] = 1
    mask[:5] = 0
    changed, r = constrain(m, np.full_like(mask, 50.0), mask, normals)
    np.testing.assert_array_equal(changed.points[:5], m.points[:5])
    np.testing.assert_array_equal(changed.triangles, m.triangles)
    assert r["max_mm"] <= LIMIT + 1.0e-10 and r["min_projected"] >= MIN_AREA
    assert abs(r["volume_pct"]) <= 100 * MAX_VOLUME
    with pytest.raises(ValueError):
        constrain(m, np.full_like(mask, np.nan), mask, normals)


def test_guarded_vertex_does_not_relay_fitting():
    m = ball([1, 2, 3], 4, n=10)
    fields = np.zeros((4, len(m.points)))
    fields[3] = 2
    fields[0, 0] = 0.3
    fields[1, 0] = 1
    fields[2, 0] = 1
    _, mask, q = guidance(m, fields)
    assert mask.sum() == 0 and not np.any(q)
    fields[2, 0] = 0
    _, mask, q = guidance(m, fields)
    assert mask[0] > 0 and q[0] > 0 and np.count_nonzero(mask) < len(mask)


def test_ranking_excludes_roughness_and_missing_coverage():
    keys = ["vertebrae_L2", "intervertebral_disc_L1_L2"]
    stats = {t: {k: {"roughness_pct": r} for k in keys} for t, r in [("a", 4), ("b", 4.01)]}
    summary = {t: {"change": {"low": 0.001, "nominal": 0.003}} for t in stats}
    rows = {f: {"matched": {k: {}}, "summary": summary} for f, k in zip(TARGETS, keys, strict=True)}
    assert ranking(rows, stats, keys) == {"a": pytest.approx(0.2)}
    rows["discs"]["matched"].clear()
    with pytest.raises(ValueError):
        ranking(rows, stats, keys)


def test_reserve_coverage_and_sign():
    required = {"stir", "ax2"}
    rows = {
        k: {
            f: {"summary": {"v9": {"change": {"low": 0.1}, "edge_margin": {"low": 0.2}}}}
            for f in TARGETS
        }
        for k in required
    }
    assert decision(rows, required) == "review"
    assert decision(rows, required | {"ax3"}) == "hold"
    rows["stir"]["discs"]["summary"]["v9"]["change"]["low"] = 0.0
    assert decision(rows, required) == "hold"


def test_slab_requires_common_support():
    rows = [{1: np.array([20, 10, 5, 5, 2])} for _ in range(6)]
    rows[0][2] = np.array([20, 10, 5, 4, 2])
    assert shared(rows) == {"planes_zero_based": [1], "delta_pp": [0.0, 0.0, 0.0]}
    rows[3].clear()
    assert shared(rows) is None


def test_viewer_extension_contract():
    assert 'data-layer="v9"' in html9()
    assert "drawSlab9(ctx,im,peer" in script9()


def test_reusable_methods_are_study_free(tmp_path):
    from zipfile import ZipFile

    from report9 import research

    research(tmp_path)
    with ZipFile(tmp_path / "v9-agent-kit.zip") as kit:
        assert len([name for name in kit.namelist() if name.endswith("SKILL.md")]) == 5
        assert kit.testzip() is None
        assert kit.read("research.html").count(b"<article ") == 44
        for name in kit.namelist():
            assert name.endswith((".md", ".txt", ".html"))
            assert b"data/spine-lab" not in kit.read(name)
