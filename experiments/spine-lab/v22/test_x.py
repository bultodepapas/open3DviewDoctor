"""Synthetic development checks for V22X."""

from dataclasses import replace

import numpy as np
import pytest
from protocol22 import development, review
from scipy import ndimage as ndi
from x import refine


@pytest.mark.parametrize("condition", ["clean", "weak", "partial", "artifact", "absent"])
def test_review(condition):
    obs, current = development(17, condition)
    before = current.copy()
    result, steps = review(obs, current, refine)
    np.testing.assert_array_equal(current, before)
    assert np.array_equal(result[obs.fixed], current[obs.fixed])
    for key in (5, 6, 7):
        assert ndi.label(result == key)[1] == 1
    if condition == "absent":
        assert np.array_equal(result, current)
        assert all(step["decision"]["decision"] == "abstain" for step in steps)
    elif condition == "clean":
        assert np.any(result != current)


def test_unreliable_signal():
    obs, current = development(202)
    for image in (
        np.zeros_like(obs.image),
        np.roll(obs.image, 2, axis=0),
        ndi.gaussian_filter(obs.image, 2),
    ):
        piece, notes = refine(replace(obs, image=image), 5, current)
        assert notes["decision"] == "abstain"
        np.testing.assert_array_equal(piece, current == 5)
