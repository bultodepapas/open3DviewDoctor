"""Development probes for the paired guide phantoms. Holdout seeds stay separate."""

import nerve_path
import nerve_phantom as phantom
import numpy as np
import pytest

SEED = 51


def test_paired_grid_and_missing_support():
    assert SEED not in phantom.HOLDOUT
    prior, truth, signal, _ = phantom.scene(SEED, "signal")
    assert prior.shape == truth.shape == (97, 3)
    np.testing.assert_array_equal(prior[[0, -1]], truth[[0, -1]])
    assert np.mean(signal(truth)) < np.mean(signal(prior))
    assert np.isnan(signal([100, 0, 0]))
    assert signal(prior.reshape(1, 97, 3)).shape == (1, 97)
    for case in phantom.CASES:
        p, t, sample, clear = phantom.scene(SEED, case)
        np.testing.assert_array_equal(p, prior)
        np.testing.assert_array_equal(t, truth)
        np.testing.assert_array_equal(sample(t), sample(t[::-1])[::-1])
        assert np.all(clear(np.stack([t, p])) >= 1.85)
        if case == "gap":
            np.testing.assert_array_equal(np.isnan(sample(t)), phantom.BAND)
            np.testing.assert_array_equal(sample(t)[~phantom.BAND], signal(t)[~phantom.BAND])
        else:
            assert np.all((sample(t) >= 0) & (sample(t) <= 1))


def test_decoy_inside_guard_has_identical_pixels():
    prior, truth, decoy, free = phantom.scene(SEED, "competing")
    _, _, restricted, guard = phantom.scene(SEED, "obstacle")
    direction = truth[48] - prior[48]
    other = prior[48] - 1.4 * direction / np.linalg.norm(direction)
    assert guard(other) < 1.85 < free(other)
    assert restricted(other) == decoy(other) < decoy(truth[48])
    np.testing.assert_array_equal(restricted(prior), decoy(prior))


def test_status_and_errors_include_rejected_proposals():
    def invalid(p, sample, clear):
        return p * np.nan, {"reason": "proposed"}

    rejected = phantom.score(SEED, "signal", invalid)
    assert rejected["rejected"] == "invalid"
    assert rejected["prior"] == rejected["refined"] > 0
    signal = phantom.score(SEED, "signal", nerve_path.refine)
    assert signal["rejected"] is None and signal["refined"] < signal["prior"]
    flat = phantom.score(SEED, "flat", nerve_path.refine)
    assert flat["reason"] == "no_peak" and flat["max_move"] == 0
    gap = phantom.score(SEED, "gap", nerve_path.refine)
    assert gap["band_refined"] == gap["band_prior"] and gap["band_max_move"] == 0
    with pytest.raises(ValueError, match="Unknown"):
        phantom.scene(SEED, "undefined")
