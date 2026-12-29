"""Rival selection on development shapes only."""

import json

import numpy as np
import pytest
from protocol20 import HIDDEN, PLANES, SCENARIOS, development, fill_cross
from r import propose
from scipy.ndimage import label


@pytest.mark.parametrize("seed", [17, 101, 202])
@pytest.mark.parametrize("scenario", SCENARIOS)
def test_rivals(seed, scenario):
    primary, cross, image, baseline = development(seed, scenario)
    result, notes = propose(primary, cross, image, baseline)
    json.dumps(notes, allow_nan=False)
    assert result.dtype == np.uint8 and result.shape == baseline.shape
    assert not np.shares_memory(result, baseline)
    np.testing.assert_array_equal(result[:, :, PLANES], primary)
    if cross is None:
        np.testing.assert_array_equal(result, baseline)
        return
    np.testing.assert_array_equal(result[PLANES], cross)
    other = fill_cross(cross)
    assert np.all((result == baseline) | (result == other))
    observed = np.union1d(primary, cross)
    np.testing.assert_array_equal(np.unique(result), observed)
    for value in observed[observed != 0]:
        assert label(result == value)[1] == 1
    disputed = HIDDEN & (baseline != other)
    assert notes["rivals"]["disputed"] == disputed.sum()
    for key, rival in (("primary", baseline), ("cross", other)):
        assert notes["selection"][key] == np.count_nonzero(disputed & (result == rival)) > 0
    if scenario == "artifact":
        assert notes["contrast"]["discounted"] > 0


def test_no_contrast_means_geometry_only():
    primary, cross, image, baseline = development(17)
    plain, _ = propose(primary, cross, None, baseline)
    for value in (0, np.nan):
        result, notes = propose(primary, cross, np.full_like(image, value), baseline)
        np.testing.assert_array_equal(result, plain)
        assert notes["contrast"]["votes"] == 0
