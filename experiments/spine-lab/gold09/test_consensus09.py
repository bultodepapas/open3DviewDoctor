"""Synthetic occupancy checks with fixed predictions and explicit coverage."""

import json
from itertools import product

import numpy as np
import pytest
from consensus09 import compare


def test_every_binary_transition_with_and_without_coverage():
    cases = np.array(list(product((False, True), repeat=5))).T.reshape(5, 4, 2, 4)
    cases.flags.writeable = False
    row = compare(*cases)
    assert row["visible"] == 16 and row["changed"] == 8
    assert row["both_positive"] == row["both_negative"] == 4
    assert row["disagree"] == 8 and row["changed_disagree"] == 4
    assert row["positive_gains"] == row["negative_gains"] == 1
    assert row["positive_losses"] == row["negative_losses"] == 1
    assert row["gains"] == row["losses"] == 2
    assert row["before"]["errors"] == row["after"]["errors"] == 4
    json.dumps(row, allow_nan=False)


def test_absolute_counts_dice_and_reverse_changes_on_same_visible_sites():
    grids = np.array(
        [
            [0, 0, 1, 1, 0, 1, 1, 0, 1],
            [1, 1, 0, 1, 1, 0, 0, 1, 0],
            [1, 1, 1, 1, 0, 0, 0, 0, 1],
            [1, 1, 1, 0, 1, 0, 0, 0, 1],
            [1, 1, 1, 1, 1, 1, 1, 1, 0],
        ],
        bool,
    ).reshape(5, 3, 1, 3)
    row = compare(*grids)
    assert row["visible"] == 8 and row["changed"] == 7
    assert row["disagree"] == 2 and row["changed_disagree"] == 1
    assert row["positive_gains"] == row["negative_gains"] == 2
    assert row["positive_losses"] == row["negative_losses"] == 1
    assert row["dice_ab"] == 3 / 4
    old, new = row["before"], row["after"]
    assert old["occupied"] == 4 and new["occupied"] == 5
    assert old["omitted"] == old["outside_both"] == 2
    assert new["omitted"] == new["outside_both"] == 1
    assert old["errors"] - new["errors"] == row["gains"] - row["losses"] == 2
    assert old["dice_a"] == 1 / 2 and old["dice_b"] == 1 / 4
    assert new["dice_a"] == new["dice_b"] == 2 / 3
    reverse = compare(grids[1], grids[0], *grids[2:])
    assert reverse["before"] == new and reverse["after"] == old
    assert reverse["gains"] == row["losses"] and reverse["losses"] == row["gains"]


def test_new_omissions_group_separately_from_existing_gaps():
    both = np.zeros((8, 8, 8), bool)
    both[2, 3, 3] = both[2, 4, 4] = both[2, 5, 5] = True
    both[3, 6, 6] = True  # A corner alone does not join 18-neighbours.
    before = both.copy()
    before[2, 3, 3] = False
    after = np.zeros_like(both)
    visible = np.ones_like(both)
    row = compare(before, after, both, both, visible)
    assert row["before"]["omission_components"]["largest"] == 1
    assert row["after"]["omission_components"]["largest"] == 3
    assert row["new_omission_components"] == {
        "count": 2,
        "largest": 2,
        "top": [{"samples": 2, "index": [2, 4, 4]}, {"samples": 1, "index": [3, 6, 6]}],
    }
    visible[2, 4, 4] = False
    clipped = compare(before, after, both, both, visible)
    assert clipped["after"]["omission_components"]["count"] == 3
    assert clipped["new_omission_components"]["largest"] == 1


def test_markers_are_bounded_but_counts_include_every_singleton():
    both = np.ones((1, 1, 25), bool)
    after = both.copy()
    after[..., ::2] = False
    row = compare(both, after, both, both, both)
    groups = row["new_omission_components"]
    assert groups["count"] == row["positive_losses"] == 13
    assert len(groups["top"]) == 10
    assert all(not after[tuple(g["index"])] for g in groups["top"])


def test_empty_pair_and_uncovered_changes_supply_no_dice():
    empty = np.zeros((2, 2, 2), bool)
    full = ~empty
    row = compare(full, empty, empty, full, empty)
    assert row["visible"] == row["changed"] == row["disagree"] == 0
    assert row["dice_ab"] is row["before"]["dice_a"] is row["after"]["dice_b"] is None
    assert row["new_omission_components"] == {"count": 0, "largest": 0, "top": []}
    json.dumps(row, allow_nan=False)
    row = compare(full, empty, empty, empty, full)
    assert row["before"]["dice_a"] == 0 and row["after"]["dice_a"] is None
    assert row["negative_gains"] == 8


def test_reject_ambiguous_or_misaligned_inputs():
    grid = np.zeros((2, 3, 4), bool)
    for other in (grid[0], grid[:1], grid[:0], grid.T):
        with pytest.raises(ValueError, match="3D"):
            compare(grid, grid, grid, grid, other)
    for other in (grid.astype(int), grid.astype(float), np.ma.array(grid, mask=True)):
        with pytest.raises(TypeError, match="boolean"):
            compare(grid, grid, other, grid, grid)
