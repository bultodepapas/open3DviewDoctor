"""Check synthetic acquisition geometry and profiles directly in world coordinates."""

import numpy as np
import pytest
import site_challenge as challenge
from scipy.special import ndtr


def test_replay_and_paired_geometry():
    n = 24
    cases = list(challenge.scenes(201, n))
    assert [key for key, _, _ in cases] == ["single", "soft", "low", "layer", "echo", "blank"]
    _, reference, offsets = cases[0]
    assert offsets.shape == (n,) and -0.8 <= offsets.min() < 0 < offsets.max() <= 0.8
    assert len(reference) == 2
    np.testing.assert_array_equal(reference[0][2], reference[1][2])
    assert not np.allclose(reference[0][0].image.affine, reference[1][0].image.affine)
    for (key, views, truth), replay in zip(cases, challenge.scenes(201, n), strict=True):
        assert replay[0] == key
        if key == "blank":
            assert truth is replay[2] is None
        else:
            np.testing.assert_array_equal(truth, offsets)
            np.testing.assert_array_equal(truth, replay[2])
        for view, original, repeat in zip(views, reference, replay[1], strict=True):
            slab, points, normal = view
            image = slab.image
            assert image.same_grid(original[0].image) and image.shape[2] == n
            np.testing.assert_array_equal(image.data, repeat[0].image.data)
            assert np.isfinite(image.data).all() and slab.scale == np.ptp(image.data)
            assert 0 < slab.thickness < image.spacing[2]
            assert image.determinant > 0 and abs(image.direction[2, 2]) < 1
            np.testing.assert_allclose(image.direction.T @ image.direction, np.eye(3), atol=1e-12)
            assert points.shape == normal.shape == (n, 3)
            np.testing.assert_array_equal(points, original[1])
            np.testing.assert_array_equal(normal, original[2])
            np.testing.assert_allclose(np.linalg.norm(normal, axis=1), 1)
            local = normal @ image.direction
            assert np.all(np.linalg.norm(local[:, :2], axis=1) > 0.70)
            indices = image.patient_to_index(points)
            np.testing.assert_array_equal(np.rint(indices[:, 2]), np.arange(n))
            assert np.all(
                np.abs(indices[:, 2] - np.arange(n)) * image.spacing[2] < slab.thickness / 2
            )
            shift = indices[:, :2] - np.array(image.shape[:2]) // 2
            assert np.all(np.abs(shift) < 0.5) and np.all(shift.std(0) > 0.1)
    with pytest.raises(ValueError, match="at least one"):
        next(challenge.scenes(201, 0))


def test_projected_exposure_matches_midpoint_integral():
    d = np.linspace(-2, 2, 41)[:, None]
    half = np.array([-0.91, -0.4, 0, 0.46, 0.93])
    distance = np.broadcast_to(d, (len(d), len(half)))
    result = challenge._average(distance, half, lambda x: ndtr(x / 0.36))
    depth = (np.arange(4096) + 0.5) / 2048 - 1
    reference = ndtr((d[:, :, None] + half[:, None] * depth) / 0.36).mean(-1)
    np.testing.assert_allclose(result, reference, atol=1e-7)


def test_target_orientation_layer_location_and_echo_decay():
    cases = {key: (views, truth) for key, views, truth in challenge.scenes(310, 48)}
    views, truth = cases["single"]
    bounds = []
    ratios = []
    for i, (slab, points, normal) in enumerate(views):
        image = slab.image
        xyz = image.index_to_patient(np.moveaxis(np.indices(image.shape), 0, -1))
        d = ((xyz - points) * normal).sum(-1) - truth
        background = cases["blank"][0][i][0].image.data
        noise = np.diff(background, n=2, axis=0).std() / np.sqrt(6)
        assert noise == pytest.approx(slab.noise, rel=0.03)
        signal = {
            key: (-1) ** i * (pair[i][0].image.data - background) / slab.noise
            for key, (pair, _) in cases.items()
        }
        amplitude = signal["single"].max((0, 1))
        weak = signal["low"].max((0, 1))
        assert 7 <= amplitude.min() < amplitude.max() <= 13
        assert 1.8 <= weak.min() < weak.max() <= 4.5
        step = signal["single"] / amplitude
        broad = signal["soft"] / amplitude
        np.testing.assert_allclose(signal["low"] / weak, step, atol=1e-12)
        for profile in (step, broad):
            np.testing.assert_array_equal(profile > 0.5, d > 0)
        assert np.all((broad * (1 - broad)).sum((0, 1)) > (step * (1 - step)).sum((0, 1)))

        # Bracket the opposing step's midpoint at actual pixel centres.
        rival = (signal["single"] - signal["layer"]) / amplitude
        ratio = rival.max((0, 1))
        assert 1.25 <= ratio.min() < ratio.max() <= 1.95
        ratios.append(ratio)
        high = rival > 0.5 * ratio
        lower = np.where(high, -np.inf, d).max((0, 1))
        upper = np.where(high, d, np.inf).min((0, 1))
        bounds.append((lower, upper))
        echo = (signal["echo"] - signal["single"]) / amplitude
        assert np.all(np.max(np.abs(echo), axis=(0, 1)) > 0.001)
        assert np.max(np.abs(echo[np.abs(d) > 5])) < 1e-5

    # A common signed gap in the allowed range must fit both acquisitions.
    lo, hi = np.max([b[0] for b in bounds], axis=0), np.min([b[1] for b in bounds], axis=0)
    assert np.all(lo < hi)
    assert np.all(((lo < -0.4) & (hi > -0.9)) | ((hi > 0.4) & (lo < 0.9)))
    assert lo.min() < -0.4 and hi.max() > 0.4
    assert not np.allclose(*ratios)
