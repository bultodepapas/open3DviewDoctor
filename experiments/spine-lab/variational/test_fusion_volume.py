"""Synthetic checks for the scalar reconstruction and its held-out path."""

from dataclasses import replace

import fusion_volume as fusion
import numpy as np
import pytest
import weave
import weave_trial as trial


def test_gradient_and_diagonal_bound_with_unequal_pitches():
    rng = np.random.default_rng(612)
    x = rng.normal(0.35, 0.12, (6, 5, 4))
    step = rng.normal(0, 0.02, x.shape)
    edges = tuple(fusion._edges((1.2, 0.7, 0.9), 3))
    sigma = 0.04

    def penalty(field):
        q = np.full_like(field, 0.01**2)
        for low, high, coefficient in edges:
            energy = coefficient * (field[low] - field[high]) ** 2
            q[low] += energy
            q[high] += energy
        return 0.75 * sigma ** (4 / 3) * np.cbrt(q).sum()

    grad = np.zeros_like(x)
    mass = np.zeros_like(x)
    fusion._regularize(x, edges, sigma, grad, mass)
    eps = 1.0e-5
    slope = (penalty(x + eps * step) - penalty(x - eps * step)) / (2 * eps)
    assert slope == pytest.approx(np.sum(grad * step), abs=1.0e-9)
    assert grad.sum() == pytest.approx(0, abs=1.0e-12)
    assert penalty(x + step) <= penalty(x) + np.sum(grad * step + 0.5 * mass * step**2)


def test_omissions_cannot_affect_initialization_noise_or_transfer():
    ref, other, _, _ = trial.scene(622, "gain")
    hidden = (3, 4)
    expected = fusion.reconstruct(ref, [other], hidden=hidden)
    assert expected.support.any()
    changed = ref.image.data.copy()
    changed[:, :, 3] = np.nan
    changed[:, :, 4] = 1.0e10
    modified = replace(ref, image=ref.image.with_data(changed), noise=999, scale=0)
    actual = fusion.reconstruct(modified, [other], hidden=hidden)
    for field in ("linear", "fused", "support", "affine", "prediction"):
        np.testing.assert_array_equal(getattr(actual, field), getattr(expected, field))
    with pytest.raises(ValueError, match="Invalid acquired"):
        fusion.reconstruct(modified, [other])


def test_rejected_views_have_no_effect_including_depth_weight():
    ref, shifted, _, _ = trial.scene(trial.DEV[0], "displaced")
    opposite = replace(shifted, image=shifted.image.with_data(1 - shifted.image.data))
    expected = fusion.reconstruct(ref, [])
    result = fusion.reconstruct(ref, [ref, shifted, opposite])
    assert not result.support.any()
    np.testing.assert_array_equal(result.fused, expected.fused)
    _, aligned, _, _ = trial.scene(trial.DEV[0], "smooth")
    disabled = fusion.reconstruct(ref, [aligned], cross=0)
    np.testing.assert_array_equal(disabled.fused, expected.fused)


def test_subdivision_and_reprojected_slabs_stay_on_native_grid():
    ref, other, _, _ = trial.scene(141, "bands")
    factor = 4
    result = fusion.reconstruct(ref, [other], factor=factor)
    assert isinstance(result, weave.Result)
    assert result.support.any()
    np.testing.assert_array_equal(result.linear[:, :, ::factor], ref.image.data.astype("f"))
    affine = result.affine.copy()
    affine[:3, 2] *= factor
    np.testing.assert_allclose(affine, ref.image.affine)
    op = weave.exposure(ref.image.shape[2], factor, ref.thickness / ref.image.spacing[2])
    np.testing.assert_allclose(result.prediction, result.fused @ op.T, atol=2.0e-7)


@pytest.mark.parametrize(
    "options", [{"hidden": (0,)}, {"hidden": (8,)}, {"hidden": (2.5,)}, {"cross": np.nan}]
)
def test_invalid_fit_options(options):
    ref, _, _, _ = trial.scene(353, "smooth")
    with pytest.raises(ValueError):
        fusion.reconstruct(ref, [], **options)


def test_development_phantoms_improve_over_weave():
    """Smoke check all three truth-based metrics on the public development split."""
    errors = []
    for case in trial.CASES:
        ref, view, truth, clean = trial.scene(trial.DEV[0], case)
        inserted = np.broadcast_to(np.arange(truth.shape[2]) % trial.FACTOR != 0, truth.shape)
        edge = inserted & (np.linalg.norm(np.gradient(truth.data), axis=0) >= 0.12)
        middle = trial.MIDDLE
        pair = []
        for method in (weave, fusion):
            full = method.reconstruct(ref, [view])
            held = method.reconstruct(ref, [view], hidden=(middle,))
            error = abs(full.fused - truth.data)
            omitted = abs(held.prediction[:, :, middle] - clean[:, :, middle])
            pair.append((error[inserted].mean(), error[edge].mean(), omitted.mean()))
        errors.append(pair)
    baseline, candidate = np.mean(errors, axis=0)
    assert np.all(candidate < baseline)
