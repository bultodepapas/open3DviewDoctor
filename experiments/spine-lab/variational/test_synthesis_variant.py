"""Synthetic checks on development scenes only."""

import numpy as np
import pytest
import ten_blend
import ten_core
import ten_scenes
import ten_transfer
import ten_trial
from synthesis_variant import solve


def test_refinement_is_independent_of_hidden_plane_and_preserves_inputs():
    ref, others, _, _ = ten_transfer.scene(13001, "thin_dark")
    masked = ten_core.prepare(ten_trial.erase(ref, 4), others, hidden=(4,))
    ordinary = ten_core.prepare(ref, others, hidden=(4,))
    candidates = ten_blend.candidates(masked)
    for value in candidates.values():
        value.setflags(write=False)
    x = solve(masked, candidates)
    assert x.shape == masked.initial.shape
    assert np.isfinite(x).all() and x.min() >= -0.080001 and x.max() <= 1.080001
    assert np.any(abs(x - candidates["adaptive"]) > 1e-6)
    np.testing.assert_array_equal(x, solve(ordinary, ten_blend.candidates(ordinary)))


@pytest.mark.parametrize("case", ten_scenes.CONTROLS)
def test_controls_do_not_create_crossings(case):
    ref, others, _, _ = ten_scenes.scene(13002, case)
    p = ten_core.prepare(ref, others)
    candidates = ten_blend.candidates(p)
    x = solve(p, candidates)
    assert np.isfinite(x).all()
    assert not len(ten_trial.surface(x, p.spacing))
    if case == "blank":
        np.testing.assert_allclose(x, candidates["adaptive"], atol=1e-6)
