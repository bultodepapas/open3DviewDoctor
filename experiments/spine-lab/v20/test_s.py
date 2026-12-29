"""V20S development checks, never run on the evaluation shapes."""

import json

import numpy as np
import pytest
from protocol20 import PLANES, SCENARIOS, development
from s import propose
from scipy import ndimage as ndi


@pytest.mark.parametrize("seed", [17, 101, 202])
@pytest.mark.parametrize("scenario", SCENARIOS)
def test_joint_competition(seed, scenario):
    primary, cross, image, baseline = development(seed, scenario)
    result, notes = propose(primary, cross, image, baseline)
    assert result.dtype == np.uint8 and result.shape == baseline.shape
    assert np.array_equal(result[:, :, PLANES], primary)
    observed = np.unique(primary)
    if cross is not None:
        assert np.array_equal(result[PLANES], cross)
        observed = np.union1d(observed, cross)
    assert np.array_equal(np.unique(result), observed)
    for label in observed[observed != 0]:
        assert ndi.label(result == label)[1] == 1
    assert notes["competition"]["changes"] > 0
    json.dumps(notes, allow_nan=False)


def test_no_anatomical_priority():
    primary, _, image, baseline = development(101)
    original, _ = propose(primary, None, image, baseline)
    swap = np.array([0, *range(11, 0, -1)], dtype=np.uint8)
    renamed, _ = propose(swap[primary], None, image, swap[baseline])
    np.testing.assert_array_equal(renamed, swap[original])


def test_flat_image():
    primary, cross, image, baseline = development(17)
    _, notes = propose(primary, cross, np.zeros_like(image), baseline)
    assert not notes["competition"]["contrast"]
