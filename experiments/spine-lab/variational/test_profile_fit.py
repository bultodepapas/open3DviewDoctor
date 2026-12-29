"""Synthetic checks for native-pixel step refinement and competing edges."""

import numpy as np
import pytest
from elastic import Slab
from margin_reader import N_FEATURES
from profile_fit import fit, refine, transition
from scipy.special import ndtr

from trasluz.core.volume import Volume


def integrate(x, width, half):
    nodes, weights = np.polynomial.legendre.leggauss(48)
    return ndtr((x[..., None] + half * nodes) / width) @ (weights / 2)


@pytest.mark.parametrize("half", [0.0, 3e-7, 0.6, 1.5])
def test_transition_and_derivatives_match_numerical_integration(half):
    x = np.linspace(-4, 4, 81)
    b, eps = 0.4, 1e-5
    h, hd, hb = transition(x, b, half, derivative=True)
    # A positive displacement moves the centre of the step towards increasing x.
    dd = (integrate(x - eps, b, half) - integrate(x + eps, b, half)) / (2 * eps)
    db = (integrate(x, b * np.exp(eps), half) - integrate(x, b * np.exp(-eps), half)) / (2 * eps)
    np.testing.assert_array_equal(transition(x, b, half), h)
    np.testing.assert_allclose([h, hd, hb], [integrate(x, b, half), dd, db], atol=3e-9, rtol=0)


def profile(
    *, half=0.6, amplitude=12.0, width=0.4, start=0.34, drift=0.0, rival=None, gain=1.0, scatter=0.0
):
    s, t = (v.reshape(1, -1) for v in np.mgrid[-10:11, -2:3])
    s, t = 0.5 * s, 0.7 * t
    signal = amplitude * integrate(s - 0.34, width, half) + drift * s + 0.8 * t
    if rival is not None:
        signal -= 8 * integrate(s - 0.34 - rival, width, half)
    # Symmetric disturbances at the same normal coordinate leave the centre unchanged.
    signal += scatter * np.sign(t) * ((s == 0.5) & (np.abs(t) == 0.7))
    return fit(
        s,
        t,
        s,
        120 + gain * signal,
        np.ones_like(s, bool),
        np.array([0.4]),
        np.array([half]),
        abs(gain),
        np.array([start]),
    )[0]


@pytest.mark.parametrize("half", [0.0, 0.6])
def test_refines_displaced_blurred_edge_with_affine_drift(half):
    score, d, sd, width, original, amp, rms, drift = profile(
        half=half, width=0.5, start=0.22, drift=0.45
    )
    assert d == pytest.approx(0.34, abs=0.005)
    assert original == 0.4 and abs(width - 0.5) < abs(original - 0.5)
    assert 0 < sd < 0.1 and score < 3.5 and rms < 0.1
    assert amp == pytest.approx(12, rel=0.03)
    assert drift == pytest.approx(6 * 0.45 / 12, abs=0.03)


def test_error_floor_scales_with_contrast_and_responds_to_local_residuals():
    clean = profile(half=0.0)
    weak = profile(half=0.0, amplitude=6)
    disturbed = profile(half=0.0, scatter=8)
    assert clean[6] < 1e-7 and clean[2] > 0
    assert weak[2] == pytest.approx(2 * clean[2], rel=1e-5)
    assert disturbed[1] == pytest.approx(clean[1], abs=1e-7)
    assert disturbed[2] > clean[2] and disturbed[6] > 1


@pytest.mark.parametrize("rival", [-1.2, 1.2])
def test_opposing_jump_survives_gain_polarity_and_drift_changes(rival):
    assert profile(drift=2)[0] < 1e-7
    expected = profile(rival=rival, drift=2)
    assert expected[0] > 3.5
    assert expected[0] == pytest.approx(profile(rival=rival)[0], abs=1e-7)
    expected[5] *= -1  # Only the signed contrast should flip.
    np.testing.assert_allclose(profile(rival=rival, drift=2, gain=-2.75), expected, atol=1e-9)


def oblique_slab(noise=1.0):
    x, y = np.mgrid[-16:17, -10:11]
    x, y, dz = x * 0.625, y * 0.5, 0.6
    s = 0.8 * x + 0.6 * dz
    lateral = (0.6 * x - 0.8 * dz) ** 2 + y**2 + 0.8**2 * 2**2 / 12
    data = np.zeros((*x.shape, 3))
    data[:, :, 1] = 120 + 12 * integrate(s + 0.05 * lateral - 0.34, 0.4, 0.6)
    return Slab(Volume(data, np.diag([0.625, 0.5, 3, 1])), 2, 12, noise)


def sample(view, indices, use, normal=(0.8, 0, 0.6)):
    raw = np.zeros((len(indices), 2, N_FEATURES))
    raw[:, 0, 0] = 0.34
    return refine(
        view,
        view.image.index_to_patient(indices),
        np.tile(normal, (len(indices), 1)),
        np.full(len(indices), 0.1),
        raw,
        np.array(use),
    )


def test_curved_oblique_profile_uses_only_selected_pixels_on_acquired_plane():
    view = oblique_slab()
    indices = [[16, 10, 0.8], [16, 10, 1.5]]
    before = sample(view, indices, [True, False])
    np.testing.assert_allclose(before[0, [1, 3, 4, 5, 6]], [0.34, 0.4, 0.4, 12, 0], atol=1e-7)
    np.testing.assert_array_equal(before[1], 0)
    view.image.data[:, :, [0, 2]] = 1e6
    np.testing.assert_array_equal(sample(view, indices, [True, False]), before)
    np.testing.assert_array_equal(sample(view, indices, [False, False]), 0)


def test_batched_footprints_with_different_pixel_counts_match_separate_fits():
    view = oblique_slab()
    indices = [[16, 10, 0.8], [16.25, 10.5, 0.8]]
    separate = np.vstack([sample(view, [point], [True]) for point in indices])
    np.testing.assert_allclose(sample(view, indices, [True, True]), separate, atol=1e-9)


@pytest.mark.parametrize("index", [[16, 10, 1.5], [16, 10, -1], [16, 10, 3]])
def test_requested_plane_must_be_available(index):
    with pytest.raises(ValueError, match="physical footprint"):
        sample(oblique_slab(), [index], [True])


def test_rejects_missing_flank_insufficient_projection_or_invalid_noise():
    with pytest.raises(ValueError, match="Incomplete profile"):
        sample(oblique_slab(), [[8, 10, 1]], [True])
    with pytest.raises(ValueError, match="physical footprint"):
        sample(oblique_slab(), [[16, 10, 1]], [True], normal=(0, 0, 1))
    with pytest.raises(ValueError, match="physical footprint"):
        sample(oblique_slab(noise=0), [[16, 10, 1]], [True])
