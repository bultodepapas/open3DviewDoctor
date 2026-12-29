"""Invented signals with known positions in the sampling frame."""

import numpy as np
import pytest
from elastic import SAMPLES, Evidence
from scale_gray import match
from scipy.special import ndtr


def rays(y, wide=False):
    return np.repeat(y[:, None, :], 9 if wide else 3, axis=1)


@pytest.mark.parametrize("wide", [False, True])
def test_sign_and_scale_independent_peaks(wide):
    sigma = np.array([0.4, 0.5, 0.6])
    shift = np.array([-0.47, 0.0, 0.43])
    step = ndtr((SAMPLES - shift[:, None]) / sigma[:, None])
    noise = 0.5 if wide else 0.08
    profiles = rays(step, wide)
    result = match(profiles, sigma, 1, noise, wide=wide)
    assert isinstance(result, Evidence)
    np.testing.assert_allclose(result.shift, shift, atol=0.06)
    assert np.all((result.weight > 0) & (result.weight <= 1))
    other = match(100 - 7 * profiles, sigma, 7, 7 * noise, wide=wide)
    np.testing.assert_allclose(other.shift, result.shift, atol=1e-10)
    np.testing.assert_allclose(other.weight, result.weight)


@pytest.mark.parametrize("wide", [False, True])
def test_constant_drift_and_outside_search_abstain(wide):
    profiles = rays(np.array([0 * SAMPLES, SAMPLES, ndtr((SAMPLES - 2) / 0.4)]), wide)
    result = match(profiles, np.full(3, 0.4), 1, 0.05, wide=wide)
    assert not result.weight.any()
    assert not result.shift.any()


def test_nearer_weak_edge_beats_stronger_rival_in_either_direction():
    x = SAMPLES
    pair = ndtr((x + 0.42) / 0.35) - 1.6 * ndtr((x - 1.48) / 0.35)
    tie = ndtr((x + 0.95) / 0.35) - ndtr((x - 0.95) / 0.35)
    profiles = rays(np.array([pair, pair[::-1], tie]))
    result = match(profiles, np.full(3, 0.35), 1.6, 0.05)
    assert np.all(result.weight[:2] > 0)
    np.testing.assert_allclose(result.shift[:2], [-0.42, 0.42], atol=0.12)
    assert result.weight[2] == 0


def test_wide_opposing_bands_and_strong_signal_abstain():
    step = ndtr((SAMPLES - 0.3) / 0.4)
    profiles = rays(np.array([step, step * 4]), wide=True)
    profiles[0, :4] *= -0.2
    result = match(profiles, np.full(2, 0.4), 4, 0.25, wide=True)
    assert not result.weight.any()


def test_an_isolated_ray_cannot_create_a_vote():
    profiles = rays(ndtr((SAMPLES[None] - 0.25) / 0.4))
    profiles[:, [0, 2], :] = 0
    result = match(profiles, np.array([0.4]), 1, 0.01)
    assert not result.weight.any()


def test_noise_only_is_fixed_after_voting():
    from benchmark_shell import acquisitions, shape
    from elastic import refine
    from shell_phantom import make_case

    labels, affine, pairs, _ = make_case(11, "flat")
    rng = np.random.default_rng(11)
    mesh = shape(labels, affine)
    views = list(acquisitions([(a + rng.normal(size=a.shape), m) for a, m in pairs]))
    motion, allowed, _ = refine(mesh, views, np.zeros(len(mesh.points), bool), matcher=match)
    assert not allowed.any()
    assert not motion.any()
