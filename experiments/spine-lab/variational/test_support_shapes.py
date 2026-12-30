"""Known-mask invariants for the independent synthetic shape experiment."""

import hashlib
import json
from collections import Counter
from pathlib import Path

import numpy as np
import pytest
import support_shapes as shapes


def test_transport_matches_second_moments_and_is_reversible():
    a = np.array([[6, 2], [2, 3]])
    b = np.array([[3, -1], [-1, 5]])
    transform = shapes._transport(a, b)
    np.testing.assert_allclose(transform @ a @ transform.T, b)
    np.testing.assert_allclose(shapes._transport(b, a), np.linalg.inv(transform))


def test_known_translation_recovers_every_hidden_plane():
    masks = np.zeros((6, 16, 20), bool)
    for z in range(6):
        masks[z, 4:8, 2 + z : 6 + z] = True
    observed = masks[::5].copy()
    observed.flags.writeable = False
    proposal = shapes.interpolate(observed)
    assert proposal.decisions == ("filled",)
    np.testing.assert_array_equal(proposal.mask, masks)
    assert not proposal.disagreement.any()
    assert not np.array_equal(shapes.control(observed), masks)


@pytest.mark.parametrize("reason", ["empty", "split", "tiny", "clipped", "jump"])
def test_rejections_keep_observations_and_never_bridge(reason):
    observed = np.zeros((4, 30, 30), bool)
    observed[:, 10:15, 10:16] = True
    if reason == "split":
        observed[1, 4:6, 4:6] = True
    else:
        observed[1] = False
        if reason == "tiny":
            observed[1, 12, 12] = True
        if reason == "clipped":
            observed[1, 0:5, 10:16] = True
        if reason == "jump":
            observed[1, 20:25, 10:16] = True
    proposal = shapes.interpolate(observed)
    assert proposal.decisions == (reason, reason, "filled")
    np.testing.assert_array_equal(proposal.mask[::5], observed)
    assert not proposal.mask[1:5].any() and not proposal.mask[6:10].any()
    assert proposal.mask[11:15].any()


def test_shape_conflict_and_diagonal_only_contact_do_not_fill():
    observed = np.zeros((2, 32, 32), bool)
    observed[:, 4:28, 4:28] = True
    observed[1, 6:26, 6:26] = False
    proposal = shapes.interpolate(observed)
    assert proposal.decisions == ("conflict",)
    assert not proposal.mask[1:-1].any()

    observed[:] = False
    observed[0, 4, 4:11] = True
    observed[1, 9, 4:11] = True
    proposal = shapes.interpolate(observed)
    assert proposal.decisions == ("disconnected",)
    assert not proposal.mask[1:-1].any()


@pytest.mark.parametrize("group", shapes.GROUPS)
def test_aliased_bend_is_invisible_to_disagreement(group):
    truth = shapes.phantom(101, group, "oblique")
    alias = shapes.phantom(101, group, "alias")
    assert not np.array_equal(truth, alias)
    np.testing.assert_array_equal(truth[::5], alias[::5])
    prediction = shapes.interpolate(truth[::5])
    assert prediction.decisions == ("filled",) * 6
    assert not prediction.disagreement[::5].any()
    assert np.any((prediction.mask != alias) & ~prediction.disagreement)
    assert np.count_nonzero(prediction.mask != truth) < np.count_nonzero(
        shapes.control(truth[::5]) != truth
    )


def test_oblique_results_replay():
    path = Path(__file__).with_name("support-results") / "shapes.json"
    receipt = json.loads(path.read_text())
    assert receipt["seeds"] == list(shapes.SEEDS)
    for group in shapes.GROUPS:
        rows = [shapes.score(seed, group, "oblique") for seed in shapes.SEEDS]
        expected = receipt["results"]["oblique"][group]
        for key, count in expected.items():
            if key != "gaps":
                assert count == sum(errors[key] for errors, _ in rows)
        assert expected["gaps"] == sum((gaps for _, gaps in rows), Counter())


def test_uneven_sampling_keeps_all_observations_and_skips_only_unsafe_gaps():
    sections = np.zeros((11, 24, 30), bool)
    for i in range(11):
        sections[i, 8:13, 2 + i : 7 + i] = True
    ids = [0, 1, 4, 6, 10]
    observed = sections[ids]
    result = shapes.interpolate(observed, positions=ids)
    assert result.decisions == ("observed", "filled", "filled", "filled")
    np.testing.assert_array_equal(result.mask, sections)
    observed[2] = False
    skipped = shapes.interpolate(observed, positions=ids)
    assert skipped.decisions == ("observed", "empty", "empty", "filled")
    np.testing.assert_array_equal(skipped.mask[ids], observed)
    assert not skipped.mask[2:6].any()
    for invalid in (
        [0, 3, 2, 7, 10],
        [0, 0, 1, 2, 3],
        [0, 1, 7, 8, 10],
        [0, 1.5, 4, 6, 10],
        [1, 2, 4, 6, 10],
        [0, 2],
    ):
        with pytest.raises(ValueError, match="increasing"):
            shapes.interpolate(observed, positions=invalid)


def test_boundary_ties_preserve_half_pixel_translation(monkeypatch):
    masks = np.zeros((2, 18, 18), bool)
    masks[0, 4:10, 5:11] = True
    masks[1, 4:10, 6:12] = True
    expected = masks[0] | masks[1]
    original = shapes.ndi.affine_transform
    for drift in (-1e-12, 0.0, 1e-12):

        def perturbed(*args, delta=drift, **kwargs):
            return original(*args, **kwargs) + delta

        monkeypatch.setattr(shapes.ndi, "affine_transform", perturbed)
        for order in (masks, masks[::-1]):
            result = shapes.interpolate(order, positions=[0, 2])
            assert result.decisions == ("filled",)
            np.testing.assert_array_equal(result.mask[1], expected)
            np.testing.assert_array_equal(result.mask[::2], order)
    assert not shapes.inside(-1e-8)


def test_extra_sections_replay_hidden_bend():
    import support_trial

    report = json.loads((Path(__file__).parent / "support-results/sections23.json").read_text())
    for name, digest in report["code_sha256"].items():
        assert hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest() == digest
    assert not set(report["seeds"]).intersection(shapes.SEEDS)
    for group in shapes.GROUPS:
        counts = Counter()
        for seed in support_trial.SEEDS:
            counts.update(support_trial.score(seed, group, "alias"))
        assert dict(counts) == report["cases"]["alias"][group]
