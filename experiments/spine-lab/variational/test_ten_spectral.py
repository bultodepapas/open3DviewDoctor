"""Synthetic transform checks independent of the experimental scene generator."""

from types import SimpleNamespace

import numpy as np
import pytest
import ten_spectral as spectral
from scipy.fft import dctn
from scipy.ndimage import convolve1d


def test_centred_svt_removes_small_singular_value_and_preserves_column_means():
    mean = np.array([2.0, 3.0])
    matrix = np.array([[4, 0], [-4, 0], [0, 1], [0, -1]]) + mean
    expected = np.array([[2, 0], [-2, 0], [0, 0], [0, 0]]) + mean
    np.testing.assert_allclose(spectral._svt(matrix, 2 * np.sqrt(2)), expected)


def test_offset_unfoldings_round_trip_on_irregular_grid():
    x = np.random.default_rng(5).normal(size=(9, 11, 7)).astype("f")
    for i in range(6):
        np.testing.assert_allclose(spectral._blocks(x, i, 0), x, atol=2e-6)


def test_starlet_synthesis_and_noise_gains():
    impulse = np.zeros((15, 15, 15))
    impulse[7, 7, 7] = 1
    np.testing.assert_allclose(spectral._starlet(impulse, 0), impulse)
    low = impulse
    for kernel, gain in ((spectral._SPLINE, 0.95654), (spectral._DILATED, 0.12034)):
        previous = low
        for axis in range(3):
            low = convolve1d(low, kernel, axis)
        assert np.linalg.norm(previous - low) == pytest.approx(gain, abs=5e-6)
    np.testing.assert_allclose(spectral._starlet(impulse, 10), low)


def test_cosine_spectrum_matches_physical_neumann_differences():
    x = np.random.default_rng(9).normal(size=(5, 8, 9))
    spacing = (2.4, 0.75, 1.1)
    laplacian = np.zeros_like(x)
    for axis, pitch in enumerate(spacing):
        diff = np.diff(x, axis=axis) / pitch**2
        laplacian -= np.diff(diff, prepend=0, append=0, axis=axis)
    spectrum = spectral._spectrum(x.shape, spacing)
    assert spectrum[0, 0, 0] == 0
    np.testing.assert_allclose(
        dctn(laplacian, norm="ortho"), spectrum * dctn(x, norm="ortho"), atol=2e-6
    )


@pytest.mark.parametrize("reconstruct", spectral.MODELS.values())
def test_fixed_point_data_response_and_bounds(reconstruct):
    pilot = np.full((9, 7, 13), 0.5, dtype="f")
    pilot.setflags(write=False)
    p = SimpleNamespace(
        pilot=pilot, gradient=lambda x: x - pilot, spacing=(0.5, 1, 2), bound=1, sigma=0.03
    )
    np.testing.assert_array_equal(reconstruct(p), pilot)
    target = np.random.default_rng(8).uniform(0, 1, pilot.shape).astype("f")
    p.gradient = lambda x: x - target
    estimate = reconstruct(p)
    assert estimate.shape == pilot.shape
    assert np.linalg.norm(estimate - target) < np.linalg.norm(pilot - target)
    np.testing.assert_array_equal(estimate, reconstruct(p))
    p.gradient = lambda x: x - 200
    np.testing.assert_allclose(reconstruct(p), 1.08)
    p.gradient = lambda x: x + 200
    np.testing.assert_allclose(reconstruct(p), -0.08)
