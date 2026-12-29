"""Regression tests using development shapes and artificial edge samples only."""

import numpy as np
import pytest
from cards19 import cards, focus
from compare19 import predict
from interface19 import compare, vote
from protocol17 import PLANES
from stress19 import challenge


@pytest.mark.parametrize("condition", ["absent", "shift", "clean", "warp"])
def test_upstream_controls_are_preserved(condition):
    case, signal, _ = challenge(101, condition)
    output = predict(case, signal)
    for branch in ("n", "o"):
        labels, note = output[branch]
        assert not labels.flags.writeable and note["flagged"] == 0
        np.testing.assert_array_equal(labels, output["m"][0])
    if condition in ("absent", "shift"):
        np.testing.assert_array_equal(output["o"][0], output["ij"][0])
        assert output["o"][1]["action"] == "upstream_fallback"


def test_intensity_is_the_only_evidence_distinguishing_paired_masks():
    runs = {}
    for name in ("patch", "real", "weak_false", "weak_real"):
        case, signal, _ = challenge(17, name)
        runs[name] = predict(case, signal)
        for value, _ in runs[name].values():
            np.testing.assert_array_equal(value[PLANES], runs[name]["ij"][0][PLANES])
    for branch in ("ij", "l", "m", "n"):
        for trial in runs.values():
            np.testing.assert_array_equal(trial[branch][0], runs["patch"][branch][0])
    assert runs["patch"]["o"][1]["primary"] == 8
    assert runs["real"]["o"][1]["secondary"] == 8
    np.testing.assert_array_equal(runs["real"]["o"][0], runs["real"]["m"][0])
    np.testing.assert_array_equal(runs["patch"]["o"][0], runs["patch"]["n"][0])
    weak, twin = runs["weak_false"]["o"], runs["weak_real"]["o"]
    np.testing.assert_array_equal(weak[0], twin[0])
    assert weak[1] == twin[1]
    assert weak[1]["unresolved"] == 8
    assert all(band[-1] == "unresolved" for band in weak[1]["bands"])


def test_a_single_column_is_detected_and_inputs_stay_read_only():
    case, signal, _ = challenge(17, "single")
    result = predict(case, signal)
    assert result["o"][1]["flagged"] == result["o"][1]["primary"] == 1
    assert not any(
        a.flags.writeable for a in (case.cross, case.primary, case.image, case.baseline, signal)
    )
    clean, original, _ = challenge(17, "clean")
    assert np.count_nonzero(case.cross != clean.cross) == 2
    np.testing.assert_array_equal(signal, original)


@pytest.mark.parametrize("name", ["patch", "real"])
def test_rescaling_or_reversing_signal_does_not_flip_a_decision(name):
    case, signal, _ = challenge(17, name)
    labels, notes = predict(case, signal)["o"]
    for altered in (signal * 2 + 7, 200 - signal):
        other, actions = predict(case, altered)["o"]
        assert notes == actions
        np.testing.assert_array_equal(labels, other)


def test_undefined_or_ambiguous_intensity_never_votes():
    levels = {1: (4, 1), 2: (14, 1)}
    for pixels in ([np.nan], [np.inf], [8.8], [50.0]):
        assert vote(levels, 1, 2, np.asarray(pixels)) == "unresolved"
    case, signal, _ = challenge(17, "patch")
    for invalid in (None, np.zeros_like(signal), np.full_like(signal, np.nan)):
        _, notes = predict(case, invalid)["o"]
        assert notes["unresolved"] == notes["flagged"] > 0
    with pytest.raises(ValueError, match="share a grid"):
        compare(case.primary, case.image, case.cross, case.baseline, signal[:-1])


def test_registered_source_cards_surround_the_disputed_region():
    case, signal, region = challenge(17, "patch")
    centre = focus(case, region)
    first, second, third = list(cards(case, signal, centre))
    lower, upper = [round(card[1][0][0] * 1000) for card in (first, second)]
    assert lower < centre["x"] < upper and upper - lower == PLANES.step
    assert all(corner[1] * 1000 == centre["y"] for corner in third[1])
    col = (centre["y"] - PLANES.start) // PLANES.step
    np.testing.assert_array_equal(third[0], np.clip(signal[:, col].T / 180, 0, 1))
