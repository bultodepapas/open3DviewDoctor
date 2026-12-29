"""Independent synthetic checks of the competing-step profile search."""

import numpy as np
import pytest
from margin_reader import box_step
from twin_fit import profile


def patch(ratio, *, half=0.4, width=0.5):
    s, t = (v.ravel() for v in np.mgrid[-10:11, -2:3])
    s, t = 0.49 * s, 0.73 * t
    r = s + 0.06 * t**2
    d = 0.23
    strong = box_step(r - d + 0.15, width, half)
    weak = box_step(r - d - 0.60, width, half)
    y = 135 + 0.41 * s - 0.7 * t + 24 * (strong - ratio * weak)
    valid = (s + t < 5.4) & (s - t > -5.7)
    return s, t, r, y, valid, width, half, 2.0, d


def evaluate(*rows):
    s, t, r, y, valid, width, half, noise, d = map(np.stack, zip(*rows, strict=True))
    assert np.all(noise == noise[0])
    return profile(s, t, r, y, valid, width, half, noise[0], d)


def direct(s, t, r, y, valid, width, half, noise, d):
    """Search the discrete model family with ordinary least squares on augmented rows."""
    s, t, r, y = (v[valid] for v in (s, t, r, y))
    weight = np.exp(-0.5 * (t / 1.2) ** 2)
    target = np.r_[np.sqrt(weight) * y / noise, 0.0]

    def solve(*steps):
        design = np.column_stack((np.ones_like(s), s, t, *steps))
        penalty = np.zeros(design.shape[1])
        penalty[1] = np.sqrt(12)
        design = np.vstack((np.sqrt(weight[:, None]) * design, penalty))
        coef = np.linalg.lstsq(design, target, rcond=None)[0]
        return np.sum((design @ coef - target) ** 2), coef

    u = np.clip(np.round((r - d) * 20), -130, 130) / 20
    single, positions = [], []
    pairs = [[], []]
    for multiplier in (0.70, 1.0, 1.30, 1.65, 2.1):
        blur = max(0.3, round(width, 1)) * multiplier
        h = {i: box_step(u - 0.15 * i, blur, round(half, 1)) for i in range(-13, 14)}
        for i in range(-4, 5):
            single.append(solve(h[i])[0])
            positions.append(i * 0.15)
        if multiplier > 1.30:
            continue
        for strong in range(-7, 8):
            a = h[strong]
            for weak, b in h.items():
                if abs(weak) < 3 or abs(strong + weak) > 18 or not 3 <= abs(weak - strong) <= 6:
                    continue
                # A constrained optimum is either feasible in the two-step basis
                # or lies on one of the rays bounding the allowed amplitude ratio.
                loss, coef = solve(a, b)
                if not 0.34 <= -coef[-1] / coef[-2] <= 0.84:
                    loss = min(solve(a - rho * b)[0] for rho in (0.34, 0.84))
                pairs[int(strong > weak)].append((loss, d + weak * 0.15))

    best = min(single)
    scale = max(1, best / (weight.sum() - 5))
    mass = np.exp((best - np.array(single)) / (2 * scale))
    mu = np.average(positions, weights=mass)
    sd = np.sqrt(np.average((np.array(positions) - mu) ** 2, weights=mass))
    (left, x1), (right, x2) = map(min, pairs)
    return [(best - left) / scale, (best - right) / scale, x1, x2, d + mu, sd]


@pytest.mark.parametrize("ratio", [0.0, 0.19, 0.61, 0.96])
def test_profile_matches_direct_penalized_fits(ratio):
    row = patch(ratio)
    actual = evaluate(row)[0]
    np.testing.assert_allclose(actual, direct(*row), atol=2e-9, rtol=0)
    if ratio == 0:
        assert actual[:2].max() < 0
    if ratio == 0.61:
        assert actual[0] > max(0, actual[1])
        assert actual[2] == pytest.approx(row[-1] + 0.60)


def test_reversing_the_normal_swaps_pair_scores_and_reflects_positions():
    row = patch(0.61)
    s, t, r, y, valid, width, half, noise, d = row
    reverse = (-s, -t, -r, y, valid, width, half, noise, -d)
    a, b = evaluate(row, reverse)
    np.testing.assert_allclose(b, [a[1], a[0], -a[3], -a[2], -a[4], a[5]], atol=1e-9, rtol=0)


def test_gain_inversion_transverse_drift_and_padding_do_not_change_the_fit():
    row = patch(0.61)
    s, t, r, y, valid, width, half, noise, d = row
    transformed = np.where(valid, 500 - 2.5 * y + 9 * t, 1e8)
    other = (s, t, r, transformed, valid, width, half, 2.5 * noise, d)
    np.testing.assert_allclose(evaluate(other), evaluate(row), atol=1e-9, rtol=0)


def test_mixed_blur_groups_and_repeated_bins_match_individual_fits():
    rows = [patch(0.52), patch(0.78, half=0.0, width=0.38), patch(0.21)]
    expected = np.vstack([direct(*row) for row in rows])
    np.testing.assert_allclose(evaluate(*rows), expected, atol=2e-9, rtol=0)
