"""Development-only invariants for centre-line transport."""

import json

import numpy as np
import pytest
from protocol20 import PLANES, SCENARIOS, SIZE, development
from q import propose
from scipy import ndimage as ndi


@pytest.mark.parametrize("seed", (17, 101, 202))
@pytest.mark.parametrize("scenario", SCENARIOS)
def test_paths_and_native_sections(seed, scenario):
    primary, cross, image, baseline = development(seed, scenario)
    result, notes = propose(primary, cross, image, baseline)
    json.dumps(notes, allow_nan=False)
    assert result.shape == SIZE and result.dtype == np.uint8
    np.testing.assert_array_equal(result[:, :, PLANES], primary)
    labels = set(np.unique(primary))
    if cross is not None:
        np.testing.assert_array_equal(result[PLANES], cross)
        labels.update(np.unique(cross))
    assert set(np.unique(result)) == labels
    for label in (6, 7):
        assert ndi.label(result == label)[1] == 1


def test_missing_or_ambiguous_anchor_blocks_transport():
    primary, _, image, baseline = development(17, "absent")
    for extra in (False, True):
        sparse = primary.copy()
        if extra:
            sparse[0, 0, 7] = 6
        else:
            section = sparse[:, :, 7]
            section[section == 6] = 0
        result, _ = propose(sparse, None, image, baseline)
        for start in (33, 38):
            assert not np.any(result[:, :, start : start + 4] == 6)
