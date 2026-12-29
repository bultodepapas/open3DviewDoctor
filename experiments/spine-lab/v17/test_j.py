"""Synthetic checks for V17J. No exam or evaluation data."""

import json

import numpy as np
import pytest
from j import propose


def test_frozen_anchors_and_bounded_correction():
    base = np.zeros((55, 55, 65), dtype=np.uint8)
    base[:, 15:26, 20] = 2
    base[3:7, 23:26, 20] = 0
    base[0, 25, 20] = 0
    base.flags.writeable = False
    out, notes = propose(base[2::5], None, None, base)
    expected = base.copy()
    expected[3:7, 23, 20] = 2
    np.testing.assert_array_equal(out, expected, strict=True)
    assert notes["changed_voxels"] == 4
    json.dumps(notes)


def test_simultaneous_new_contact_is_blocked():
    base = np.zeros((55, 55, 65), dtype=np.uint8)
    base[:, 15:26, 20] = 1
    base[:, 26:37, 20] = 2
    base[3:7, 25:27, 20] = 0
    out, notes = propose(base[2::5], None, None, base)
    np.testing.assert_array_equal(out, base)
    assert notes["protected_edits"] == 8


def test_split_profile_breaks_the_run():
    base = np.zeros((55, 55, 65), dtype=np.uint8)
    base[:, 15:26, 20] = 1
    base[3:7, 25, 20] = 0
    base[12, 19, 20] = 0  # Only two valid anchors precede the split.
    out, notes = propose(base[2::5], None, None, base)
    np.testing.assert_array_equal(out, base)
    assert notes["abstained_profiles"] > 0


def test_merging_a_separate_component_reverts_the_label():
    base = np.zeros((55, 55, 65), dtype=np.uint8)
    base[:, 15:26, 20] = 3
    base[3:7, 25, 20] = 0
    base[4, 25, 21] = 3
    out, notes = propose(base[2::5], None, None, base)
    np.testing.assert_array_equal(out, base)
    assert notes["reverted_labels"] == [3]


def test_anchor_mismatch_is_rejected():
    base = np.zeros((55, 55, 65), dtype=np.uint8)
    primary = base[2::5].copy()
    primary[0, 15, 20] = 1
    with pytest.raises(ValueError, match="unchanged primary"):
        propose(primary, None, None, base)
