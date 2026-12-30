"""Only synthetic crops enter these checks."""

import numpy as np
import profile23 as model
import profile_trial as phantom
import pytest


def test_partial_regression():
    rng = np.random.default_rng(23)
    xy = rng.normal(size=(54, 2))
    basis = np.c_[np.ones(len(xy)), xy]
    maps = np.hstack(model.templates(xy))
    y = 0.7 + 0.12 * maps[:, 1] + 0.04 * xy[:, 1]
    active = np.arange(len(y)) % 3 != 0
    _, errors = model.predict(active, basis, maps, y)
    assert errors[:, 1].max() < 1e-22
    altered = y.copy()
    altered[~active] += 0.25
    _, changed = model.predict(active, basis, maps, altered)
    np.testing.assert_array_equal(changed[active], errors[active])
    np.testing.assert_allclose(changed[~active, 1], 0.25**2)
    _, flipped = model.predict(active, basis, maps, 1 - y)
    assert flipped[:, 1].sum() > 0.01


@pytest.mark.parametrize("case", phantom.CASES)
def test_axis_exchange(case):
    for seed in (41, 47, 51):
        y, q, p = phantom.patch(seed, case, 0)
        assert model.assess(y, q, p) == model.assess(y.T, q[::-1], p[::-1])


def test_freeze_and_abstentions():
    y, uv, pitch = phantom.patch(51, "single", 0)
    y.flags.writeable = False
    assert model.assess(y, [0, 0], pitch) == "incomplete"
    assert model.assess(np.full_like(y, 123), uv, pitch) == "weak"
    assert model.assess(y, uv, [3, 3]) == "incomplete"
    with pytest.raises(ValueError):
        model.assess(y, uv, [np.nan, 1])
    with pytest.raises(ValueError):
        model.verdict(["compact"])
    assert model.verdict(["compact", "edge"]) == "competing"
    assert model.verdict(["compact", "ambiguous"]) == "unresolved"


def test_alternative_shapes_and_alias():
    for i in range(41, 46):
        for k in (0, 1):
            np.testing.assert_array_equal(
                phantom.patch(i, "single", k)[0], phantom.patch(i, "alias", k)[0]
            )
        for case in ("stripe", "pair", "mixed"):
            pair = [phantom.patch(i, case, k) for k in range(2)]
            assert all(phantom.ring(*hit) for hit in pair)
            assert model.verdict([model.assess(*hit) for hit in pair]) != "compact"
