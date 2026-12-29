"""V22Y checks on the development sections only."""

from dataclasses import replace

import numpy as np
import pytest
from protocol22 import development, review
from y import refine


@pytest.mark.parametrize("scenario", ["clean", "weak", "partial", "artifact", "absent"])
def test_vote_locks_and_coverage(scenario):
    obs, base = development(17, scenario)
    result, steps = review(obs, base, refine)
    assert len(steps) == 3
    if scenario == "absent":
        np.testing.assert_array_equal(result, base)
        assert all(s["decision"]["decision"] == "missing crossing sections" for s in steps)
    else:
        assert np.any(result != base)
        for step in steps:
            notes = step["decision"]
            assert len(notes["validation_errors"]) == 2
            assert notes["decision"] == "accepted"


def test_flat_signal_keeps_original():
    obs, base = development(101)
    flat = replace(obs, image=np.zeros_like(obs.image))
    result, notes = refine(flat, 6, base)
    np.testing.assert_array_equal(result, base == 6)
    assert notes["decision"] == "insufficient evidence"
