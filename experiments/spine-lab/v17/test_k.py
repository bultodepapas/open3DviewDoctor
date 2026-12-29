"""Agreement and abstention checks on the V17 development grid."""

import numpy as np
from k import propose
from protocol17 import HIDDEN, PLANES, SIZE, candidate, phantom


def test_aligned_cross_improves_gaps_without_repairing_primary_damage():
    case = phantom(17, damaged=True)
    original = case.primary.copy()
    result, notes = candidate("k", case)

    assert not notes["abstained"]
    assert notes["changed"] == np.count_nonzero(result != case.baseline)
    np.testing.assert_array_equal(result[PLANES], original)
    np.testing.assert_array_equal(case.primary, original)
    before = np.count_nonzero(case.baseline[HIDDEN] != case.truth[HIDDEN])
    assert np.count_nonzero(result[HIDDEN] != case.truth[HIDDEN]) < before


def test_translated_cross_preserves_baseline():
    case = phantom(17, shift=2)
    result, notes = candidate("k", case)

    assert notes["abstained"] and notes["changed"] == 0
    assert notes["reason"] == "insufficient_agreement"
    np.testing.assert_array_equal(result, case.baseline)
    assert not np.shares_memory(result, case.baseline)


def test_perfect_agreement_is_insufficient_when_shifts_tie():
    flat = np.zeros(SIZE, np.uint8)
    flat[:, :, 10:23] = 1
    flat[:, :, 23:31] = 2
    flat[:, :, 31:44] = 3
    result, notes = propose(flat[PLANES], None, flat[:, PLANES], flat)

    assert notes["conflicts"] == notes["best_shift_conflicts"] == 0
    assert notes["abstained"] and notes["reason"] == "ambiguous_alignment"
    np.testing.assert_array_equal(result, flat)
