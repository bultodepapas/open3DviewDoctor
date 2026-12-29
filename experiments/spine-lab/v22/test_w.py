"""Synthetic development checks for the two-face fit."""

import numpy as np
import pytest
from protocol22 import GROUPS, development, review
from scipy import ndimage as ndi
from w import refine


@pytest.mark.parametrize("scenario", ["clean", "weak", "artifact", "partial", "absent"])
def test_w_locks_and_support(scenario):
    obs, base = development(17, scenario)
    original = base.copy()
    revised, records = review(obs, base, refine)
    np.testing.assert_array_equal(base, original)
    np.testing.assert_array_equal(revised[obs.fixed], obs.known[obs.fixed])
    locked = ~np.isin(base, (0, *GROUPS[1]))
    np.testing.assert_array_equal(revised[locked], base[locked])
    for record in records:
        key = record["key"]
        notes = record["decision"]
        if obs.xfill is None:
            assert notes["decision"] == "abstain"
            np.testing.assert_array_equal(revised == key, base == key)
        else:
            assert notes["decision"] == "refine"
            assert ndi.label(revised == key)[1] == 1
            offset = 2 * GROUPS[1].index(key)
            for i, face in enumerate(("lower", "upper")):
                supported = GROUPS[2][offset + i] in obs.keys
                assert (notes[f"{face}_cap_columns"] > 0) == supported
