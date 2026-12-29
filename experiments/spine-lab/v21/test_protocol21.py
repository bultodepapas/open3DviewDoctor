"""Synthetic-only checks for observation coverage, ordered locking and fair scoring."""

import numpy as np
import pytest
from assemble21 import METHODS, assemble, score
from protocol21 import GROUPS, HIDDEN, KEYS, PLANES, SCENARIOS, SIZE, challenge, development
from scipy import ndimage as ndi

from trasluz.core.hashing import sha256_bytes


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_support_is_exact_and_read_only(scenario):
    obs, truth = challenge(101, scenario)
    assert obs.known.shape == obs.fixed.shape == obs.image.shape == SIZE
    assert obs.fixed[:, :, PLANES].all()
    assert not obs.fixed[HIDDEN].any()
    assert all(
        a is None or not a.flags.writeable
        for a in (obs.image, obs.known, obs.fixed, obs.xfill, obs.zfill, truth)
    )
    assert not obs.known[~obs.fixed].any()
    np.testing.assert_array_equal(obs.known[obs.fixed], truth[obs.fixed])
    assert set(obs.keys) == set(np.unique(obs.known)) - {0}
    assert (obs.xfill is None) == (scenario == "absent")
    if scenario == "absent":
        assert set(GROUPS[2]).isdisjoint(obs.keys)
        assert set(GROUPS[2]) <= set(np.unique(truth))
    elif scenario == "partial":
        assert set(KEYS) - set(obs.keys) == {10, 17, 22, 27}
    else:
        assert obs.keys == KEYS


@pytest.mark.parametrize("arm", METHODS)
def test_each_snapshot_reconstructs_the_preceding_steps(arm):
    obs = development(17)
    final, steps = assemble(obs, METHODS[arm])
    snapshot = np.zeros_like(final)
    assert len(steps) == len(obs.keys) == 27
    assert [s["key"] for s in steps if s["key"] in GROUPS[1]] == [5, 6, 7]
    for step in steps:
        key = step["key"]
        piece = final == key
        assert ndi.label(piece)[1] == 1
        snapshot[piece] = key
        assert sha256_bytes(snapshot.tobytes()) == step["sha256"]


def test_missing_or_repeated_piece_and_overlapping_claims_fail():
    obs = development(17)
    first = obs.known == 1
    second = obs.known == 2
    for bad in (
        [],
        [(1, first, {}), (1, first, {})],
        [(1, first, {}), (2, first | second, {})],
        [(1, second, {})],
    ):
        with pytest.raises(ValueError):
            assemble(obs, lambda _, proposal=bad: iter(proposal))


def test_xor_counts_both_parts_but_hidden_error_only_once():
    a = np.zeros(SIZE, dtype=np.uint8)
    b = a.copy()
    a[4, 4, 4] = 1
    b[4, 4, 4] = 5
    result = score(a, b)
    assert result["hidden"] == 1
    assert result["xor"]["bone"] == result["xor"]["disc"] == 1
