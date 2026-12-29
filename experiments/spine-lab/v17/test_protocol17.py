"""Controls for the shared synthetic evaluation, independent of the proposed methods."""

import numpy as np
from compare17 import errors
from protocol17 import HIDDEN, PLANES, phantom


def test_scorer_never_counts_either_input_plane_as_hidden():
    case = phantom(17)
    np.testing.assert_array_equal(case.baseline[PLANES], case.primary)
    assert HIDDEN.sum() == 44 * 44 * 65
    mutated = case.truth.copy()
    mutated[PLANES] = 0
    mutated[:, PLANES] = 0
    counts = errors(mutated, case.truth)
    assert counts["hidden"] == 0 and counts["native"] > 0
    mutated[24, 24, 32] = 0
    counts = errors(mutated, case.truth)
    assert counts["hidden"] == counts["tile_hidden"] == 1


def test_inputs_are_paired_and_local_corruption_is_invisible_at_intersections():
    control = phantom(17)
    damaged = phantom(17, damaged=True)
    warped = phantom(17, warp=True)
    np.testing.assert_array_equal(control.image, damaged.image)
    np.testing.assert_array_equal(control.cross, damaged.cross)
    np.testing.assert_array_equal(control.truth, damaged.truth)
    assert np.any(control.primary != damaged.primary)
    np.testing.assert_array_equal(control.primary, warped.primary)
    np.testing.assert_array_equal(control.cross[PLANES], warped.cross[PLANES])
    assert np.any(control.cross != warped.cross)
