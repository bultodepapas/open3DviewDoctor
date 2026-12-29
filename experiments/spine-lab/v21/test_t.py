"""V21T checks use observed sections and invented profile rows only."""

import json

import numpy as np
import pytest
from protocol21 import development
from t import _profiles, steps


@pytest.mark.parametrize("seed", [17, 101, 202])
@pytest.mark.parametrize("scenario", ["clean", "weak", "artifact", "absent", "partial"])
def test_piece_locks(seed, scenario):
    obs = development(seed, scenario)
    order = (1, 8, 5, 9, 2, 10, 6, 11, 3, 12, 7, 13, 4, *range(14, 28))
    built = np.zeros_like(obs.known)
    seen = []
    for key, mask, notes in steps(obs):
        assert mask.dtype == bool and mask.shape == built.shape
        assert not mask.flags.writeable
        assert mask.any() and not built[mask].any()
        built[mask] = key
        seen.append(key)
        json.dumps(notes, allow_nan=False)
        if seed == 202 and scenario == "absent" and key == 11:
            assert notes["review_gap"] and notes["components"] == 2
            assert notes["sections"] == 1
        if obs.xfill is None:
            assert notes["axis"] == "z"
    assert seen == [k for k in order if k in obs.keys]
    np.testing.assert_array_equal(built[obs.fixed], obs.known[obs.fixed])


def test_shifted_profiles_do_not_interpolate_through_split_or_missing_rows():
    rows = np.zeros((10, 3, 12), bool)
    # The crop starts one cell after the first sampled plane.
    rows[4, :, 2:5] = True
    rows[9, :2, 7:10] = True
    rows[9, 1, 8] = False
    scores, pairs, sections = _profiles(rows, 3)
    assert pairs == 1 and sections == 2
    np.testing.assert_array_equal(np.flatnonzero(scores[6, 0] > 0), [4, 5, 6])
    assert not scores[:, 1:].any()
    assert not scores[:5].any() and not scores[9:].any()
