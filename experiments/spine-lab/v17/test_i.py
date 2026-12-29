"""Independent geometric controls for the V17I synthetic mask proposal."""

import json

import numpy as np
from i import fill, propose
from scipy import ndimage as ndi


def _blocks():
    labels = np.zeros((11, 55, 65), dtype=np.uint8)
    labels[2:9, 12:42, 6:24] = 1
    labels[3:8, 15:37, 26:34] = 2
    labels[2:9, 12:42, 36:54] = 3
    return labels


def test_only_the_two_native_defects_change_before_refilling():
    truth = _blocks()
    image = ndi.gaussian_filter(np.where(truth, 120.0, 20.0), sigma=(0, 0.7, 0.7))
    image += np.random.default_rng(17).normal(0, 3, size=image.shape)
    image = image.astype(np.float32)
    image[7, 42:45, 10:16] = 120  # Attached bright distractor on a straight edge.
    labels = truth.copy()
    labels[4, 12:15, 13:19] = 0
    labels[6, 37:40, 28:32] = 2
    baseline = fill(labels)
    for array in (labels, image, baseline):
        array.setflags(write=False)

    result, notes = propose(labels, image, None, baseline)
    json.dumps(notes, allow_nan=False)
    assert notes["edited_slices"] == 2
    assert notes["added_primary"] == 18 and notes["removed_primary"] == 12
    np.testing.assert_array_equal(result, fill(truth))


def test_abstain_at_shared_boundary_or_with_no_contrast():
    truth = _blocks()
    truth[4, 15:37, 24:26] = 1
    labels = truth.copy()
    labels[4, 20:26, 23:26] = 0  # Missing pixels abut the next label.
    baseline = fill(labels)
    for image in (np.float32(truth > 0), np.zeros_like(labels, dtype=np.float32)):
        result, notes = propose(labels, image, None, baseline)
        assert notes["abstained"]
        assert not np.shares_memory(result, baseline)
        np.testing.assert_array_equal(result, baseline)
