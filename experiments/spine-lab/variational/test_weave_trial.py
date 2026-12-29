"""Check synthetic acquisition, pairing and scoring without using held-out seeds."""

import numpy as np
import pytest
import weave_trial as trial


def test_box_average_follows_world_axis():
    xyz = np.array([[1, 0, 0], [2, 1, 3]])
    # A quadratic distinguishes an exposure average from a central point sample.
    variance = trial.THICKNESS**2 * (1 - 1 / 12**2) / 12
    for axis, weight in zip(np.eye(3), (0, 1, 2), strict=True):
        values = trial._average(lambda x, y, z: x + y**2 + 2 * z**2, xyz, axis)
        np.testing.assert_allclose(values, np.array([1, 21]) + weight * variance)


def test_native_grids_and_paired_perturbations():
    reference, other, truth, clean = trial.scene(122, "smooth")
    assert reference.image.direction[:, 2] @ other.image.direction[:, 2] == 0
    np.testing.assert_allclose(truth.spacing, [0.9, 0.9, 0.9])
    np.testing.assert_allclose(truth.origin, reference.image.origin)
    assert np.max(abs(clean - truth.data[:, :, ::3])) > 0.1
    assert (reference.image.data - clean).std() == pytest.approx(reference.noise, rel=0.05)
    for case in ("gain", "displaced", "noise"):
        ref, second, dense, native = trial.scene(122, case)
        np.testing.assert_array_equal(dense.data, truth.data)
        np.testing.assert_array_equal(native, clean)
        np.testing.assert_allclose(
            (ref.image.data - native) / ref.noise,
            (reference.image.data - clean) / reference.noise,
        )
        assert not np.allclose(second.image.data, other.image.data)


def test_score_targets_and_withholding(monkeypatch):
    original = trial.reconstruct
    hidden_calls = []

    def inspect(reference, others, **kwargs):
        if kwargs.get("hidden"):
            assert kwargs["hidden"] == (trial.MIDDLE,)
            assert np.isnan(reference.image.data[:, :, trial.MIDDLE]).all()
            hidden_calls.append(kwargs["cross"])
        return original(reference, others, **kwargs)

    monkeypatch.setattr(trial, "reconstruct", inspect)
    rows = trial.run([143])
    assert [(r["case"], r["method"]) for r in rows] == [
        (case, method) for case in trial.CASES for method in trial.METHODS
    ]
    assert hidden_calls == [0, 1] * len(trial.CASES)
    assert all(0 <= row[key] < 1 for row in rows for key in trial.METRICS)

    reference, _, truth, clean = trial.scene(143, "smooth")
    data = reference.image.data
    midpoint = (data[:, :, 3] + data[:, :, 5]) / 2
    expected = abs(midpoint - clean[:, :, 4]).mean()
    assert rows[0]["hidden_mae"] == pytest.approx(expected, abs=1e-7)
    # Direct two-point interpolation on the two inserted planes in every gap.
    errors = []
    boundaries = []
    magnitude = np.sqrt(sum(g**2 for g in np.gradient(truth.data)))
    for offset in (1, 2):
        values = ((3 - offset) * data[:, :, :-1] + offset * data[:, :, 1:]) / 3
        error = abs(values - truth.data[:, :, offset::3])
        errors.append(error.ravel())
        boundaries.append(error[magnitude[:, :, offset::3] >= 0.12])
    assert rows[0]["inserted_mae"] == pytest.approx(np.concatenate(errors).mean(), abs=1e-7)
    assert rows[0]["edge_mae"] == pytest.approx(np.concatenate(boundaries).mean(), abs=1e-7)
