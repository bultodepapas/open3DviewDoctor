"""Exercise V18L decisions using only development shapes and hand-built profiles."""

import numpy as np
import pytest
from hybrid18 import _conflict, _transitions, checkpoints, k, local_veto, protect
from protocol17 import HIDDEN, PLANES, SIZE
from stress18 import challenge


def run_dev(scenario, seed=17):
    case, region = challenge(seed, scenario)
    for data in (case.primary, case.image, case.cross, case.baseline):
        if data is not None:
            data.flags.writeable = False
    return case, region, checkpoints(case.primary, case.image, case.cross, case.baseline)


@pytest.mark.parametrize("scenario", ["absent", "shift"])
def test_global_rejection_uses_corrected_single_view(scenario):
    case, _, stages = run_dev(scenario)
    assert stages["ijk"][1]["abstained"]
    assert stages["l"][1]["action"] == "no_secondary_change"
    assert np.any(stages["i"][0][PLANES] != case.primary)
    np.testing.assert_array_equal(stages["l"][0], stages["ij"][0])


def test_compatible_secondary_preserves_corrected_anchors_and_adds_information():
    case, _, stages = run_dev("damage")
    for result, _ in stages.values():
        assert not result.flags.writeable
        np.testing.assert_array_equal(result[PLANES], stages["i"][0][PLANES])
    ij, guarded = stages["ij"][0], stages["l"][0]
    assert stages["l"][1]["retained"] > 0
    assert (guarded != case.truth)[HIDDEN].sum() < (ij != case.truth)[HIDDEN].sum()


def test_bad_sample_never_reaches_the_retry(monkeypatch):
    case, region, stages = run_dev("local_warp", seed=101)
    ij, proposal = stages["ij"][0], stages["ijk"][0]
    veto = local_veto(ij[PLANES], case.cross)
    assert veto[region.any(axis=2)].all()
    assert not veto[PLANES].any()
    assert (proposal != ij)[region].any()
    calls = []

    def retry(anchors, image, cross, baseline):
        calls.append(cross)
        # Even a retry trying to restore the old errors must respect the lock.
        return proposal, {"abstained": False}

    monkeypatch.setattr(k, "propose", retry)
    result, note = protect(ij[PLANES], case.cross, ij, proposal)
    assert note["blocked"] > 0
    assert len(calls) == 1
    mask = veto[:, PLANES]
    np.testing.assert_array_equal(calls[0][mask], ij[:, PLANES][mask])
    np.testing.assert_array_equal(calls[0][~mask], case.cross[~mask])
    np.testing.assert_array_equal(result[veto], ij[veto])
    np.testing.assert_array_equal(stages["l"][0][region], ij[region])


@pytest.mark.parametrize("sign", [-1, 1])
def test_coherent_shifts_and_ambiguous_boundaries(sign):
    edges = {(0, 1): 4, (1, 2): 9, (2, 0): 14}
    assert not _conflict(edges, edges, edges, 2, 5)
    assert not _conflict(edges, edges, {**edges, (1, 2): 9 + sign}, 2, 5)
    assert _conflict(edges, edges, {**edges, (1, 2): 9 + 2 * sign}, 2, 5)
    assert _conflict(edges, edges, {key: z + sign for key, z in edges.items()}, 2, 5)
    assert _conflict(edges, edges, {(0, 1): 4, (1, 0): 14}, 2, 5)
    assert not _transitions(np.array([0, 1, 0, 1, 0]))


def test_disconnected_change_reverts_to_prior():
    prior = np.zeros(SIZE, dtype=np.uint8)
    changed = prior.copy()
    changed[4, 4, 4] = 1
    result, note = protect(prior[PLANES], prior[:, PLANES], prior, changed)
    assert note["action"] == "connectivity_fallback"
    np.testing.assert_array_equal(result, prior)


@pytest.mark.parametrize(
    ("offsets", "selective"),
    [
        ([0, 3, 0, 0], False),
        ([3, 0, 3, 0], False),
        ([0, 3, -3, 0], False),
        ([0, -2, -2, 0], True),
        ([1, 2, 2, 1], True),
    ],
)
def test_selective_requires_two_neighbours_and_the_same_sign(offsets, selective):
    # A genuine curved profile and a shifted flat one can give identical observations.
    profile = np.digitize(np.arange(SIZE[2]), [5, 15, 19, 31]) % 4
    primary = np.broadcast_to(profile, SIZE)[PLANES]
    cross = np.broadcast_to(profile, SIZE)[:, PLANES].copy()
    for x, shift in enumerate(offsets, start=23):
        cross[x, 5] = np.roll(profile, shift)
    assert local_veto(primary, cross)[24, 27]
    assert bool(local_veto(primary, cross, selective=True)[24, 27]) == selective


def test_selective_misses_a_single_shifted_interface():
    profile = np.digitize(np.arange(SIZE[2]), [5, 15, 19, 31]) % 4
    primary = np.broadcast_to(profile, SIZE)[PLANES]
    cross = np.broadcast_to(profile, SIZE)[:, PLANES].copy()
    cross[24:26, 5, 15:17] = 1
    assert local_veto(primary, cross)[24, 27]
    assert not local_veto(primary, cross, selective=True).any()


def test_followup_changes_no_other_candidate_and_uses_fresh_shapes():
    from compare18 import FOLLOWUP, SEEDS

    assert len(set(FOLLOWUP)) == 8
    assert set(FOLLOWUP).isdisjoint(SEEDS)
    case, _, original = run_dev("local_warp", seed=101)
    trial = checkpoints(case.primary, case.image, case.cross, case.baseline, followup=True)
    for arm, (labels, notes) in original.items():
        np.testing.assert_array_equal(trial[arm][0], labels)
        assert trial[arm][1] == notes
    assert trial["m"][1]["blocked"] > 0
