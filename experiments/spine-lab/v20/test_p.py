"""Check the build order, evidence boundaries and controls using development shapes."""

import json

import numpy as np
import pytest
from p import passes, propose
from protocol20 import GROUPS, HIDDEN, NAMES, PLANES, SCENARIOS, SIZE, development
from scipy import ndimage as ndi


@pytest.mark.parametrize("scenario", SCENARIOS)
@pytest.mark.parametrize("seed", [17, 101, 202])
def test_replay_of_all_five_passes(seed, scenario):
    args = development(seed, scenario)
    primary, cross, _, _ = args
    assert all(not a.flags.writeable for a in args if a is not None)
    prior = np.zeros(SIZE, dtype=np.uint8)
    allowed = {0}
    for (arr, log), family, group in zip(passes(*args), NAMES, GROUPS, strict=True):
        allowed.update(group)
        assert not arr.flags.writeable and log["family"] == family
        assert set(np.unique(arr)) <= allowed
        np.testing.assert_array_equal(arr[prior != 0], prior[prior != 0])
        assert set(np.unique(arr[prior == 0])) <= {0, *group}
        for v in group:
            assert ndi.label(arr == v)[1] == int(v in primary)
        prior = arr
    np.testing.assert_array_equal(prior[:, :, PLANES], primary)
    if cross is not None:
        np.testing.assert_array_equal(prior[PLANES], cross)
    if scenario == "no_organs":
        assert log["built"] == [] and log["omitted"] == [10, 11]
    result, logs = propose(*args)
    json.dumps(logs, allow_nan=False)
    np.testing.assert_array_equal(result, prior)


def test_signal_stress_and_missing_views_do_not_change_sample_targets():
    a, b, image, base = development(17)
    for name in ("weak", "artifact", "absent"):
        primary, cross, pixels, control = development(17, name)
        np.testing.assert_array_equal(a, primary)
        np.testing.assert_array_equal(base, control)
        if name == "absent":
            assert cross is None
            np.testing.assert_array_equal(image, pixels)
        else:
            np.testing.assert_array_equal(b, cross)
            assert np.any(image != pixels)
    assert not HIDDEN[PLANES].any() and not HIDDEN[:, :, PLANES].any()


def test_conflicting_intersections_never_overwrite_a_measured_label():
    primary, cross, image, base = development(17)
    bad = cross.copy()
    bad[0, 0, 2] = 1
    with pytest.raises(ValueError, match="Conflicting"):
        propose(primary, bad, image, base)
