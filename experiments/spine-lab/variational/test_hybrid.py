"""A sparse patch can delegate to the prior but cannot outvote a usable fit."""

from pathlib import Path

import compare_hybrid as trial
import fusion
import hybrid
import margins
import numpy as np
import pytest
from scipy.sparse import diags
from test_cross import prepared


def test_patch_abstention_respects_locks():
    edges = diags([np.ones(8), np.ones(8)], [-1, 1], shape=(9, 9), format="csr")
    support = np.arange(9) != 4
    fitted = np.zeros(9, dtype=bool)
    fitted[0] = True
    np.testing.assert_array_equal(hybrid.fallback(edges, support, fitted), np.arange(9) > 4)
    assert not hybrid.fallback(edges, np.zeros_like(support), fitted).any()


def test_no_change_to_dense_grants_and_bounded_sparse_intervals():
    args, _, samples, axes = prepared()
    refs, raw, dual, extra, test, _, fixed = args
    model = fusion.Model(refs, raw, dual, extra, test, fixed, samples, axes)
    strict = model.edit("sharp")
    np.testing.assert_array_equal(strict.step, hybrid.edit(model, trial.RULE).step)
    model.geometric[:] = 0
    old = model.edit("repeat")
    result = hybrid.edit(model, trial.RULE)
    assert result.allowed.any()
    assert not result.step[fixed].any()
    assert (abs(result.lower + result.upper) <= 0.5 * abs(old.lower + old.upper)).all()
    margins.verify(refs, old, result.step)
    model.auxiliary[old.allowed] = [-1.5, 0.01]
    assert not hybrid.edit(model, trial.RULE).step.any()


def test_tiled_challenge_and_replay():
    folder = Path(__file__).parent / "hybrid-results"
    assert trial.verify(folder) == trial.RULE
    rows = trial.base.read(folder / "comparison.csv")
    next(r for r in rows if r["case"] == "empty_saddle" and r["method"] == trial.RULE)["peak"] = (
        0.02
    )
    with pytest.raises(ValueError, match="Control motion"):
        trial.verify_rows(rows)
