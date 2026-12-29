"""Adversarial and replay checks against synthetic development shapes."""

import numpy as np
import pytest
from compare22 import METHODS, disc_scores
from protocol21 import HIDDEN, challenge
from protocol22 import DISCS, development, review, start
from scipy import ndimage as ndi
from stress22 import signal, trial

from trasluz.core.hashing import sha256_bytes


def test_stress_inputs_share_the_same_clean_signal_rule():
    obs, truth = challenge(101, "clean")
    np.testing.assert_array_equal(signal(101, truth), obs.image)
    _, scallop = trial(101, "irregular")
    key = DISCS[101 % 3]
    assert np.any((truth == key) & (scallop == 0))
    np.testing.assert_array_equal(scallop[truth != key], truth[truth != key])
    _, shifted = trial(101, "offset")
    np.testing.assert_array_equal(shifted[:, :, 2:], truth[:, :, :-2])


@pytest.mark.parametrize("scenario", ["irregular", "missing_disc", "offset"])
def test_checkpoint_replay_and_support(scenario):
    obs, truth = trial(17, scenario)
    base = start(obs)
    if scenario == "missing_disc":
        assert DISCS[17 % 3] not in obs.keys
        assert not np.any(truth == DISCS[17 % 3])
    for refine in METHODS.values():
        output, steps = review(obs, base, refine)
        assert not output.flags.writeable
        assert [s["key"] for s in steps] == [k for k in DISCS if k in obs.keys]
        assert set(np.unique(output)) == {0, *obs.keys}
        np.testing.assert_array_equal(output[obs.fixed], obs.known[obs.fixed])
        replay = base.copy()
        for step in steps:
            k = step["key"]
            replay[replay == k] = 0
            replay[output == k] = k
            assert sha256_bytes(replay.tobytes()) == step["sha256"]
        np.testing.assert_array_equal(replay, output)
        for d in disc_scores(output, base, truth, obs.keys):
            k = d["key"]
            old = int(((base == k) ^ (truth == k))[HIDDEN].sum())
            assert old - d["fixed"] + d["introduced"] == d["extra"] + d["missing"]


@pytest.mark.parametrize("bad", ["sample", "occupied", "split", "dtype", "notes"])
def test_invalid_edits_fail_closed(bad):
    obs, base = development(17)

    def violate(obs, key, labels):
        mask = labels == key
        if bad == "sample":
            mask[obs.fixed] = False
        if bad == "occupied":
            mask[(labels == 1) & ~obs.fixed] = True
        if bad == "split":
            mask[0, 0, 0] = True
            assert ndi.label(mask)[1] > 1
        if bad == "dtype":
            mask = mask.astype(np.uint8)
        return mask, {"decision": float("nan") if bad == "notes" else "change"}

    with pytest.raises(ValueError):
        review(obs, base, violate)
