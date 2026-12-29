"""Test the forward model, its adjoint and the protected interpolation path."""

from dataclasses import replace

import numpy as np
import pytest
import weave
import weave_build
import weave_trial


def test_exact_box_averages_and_physical_crop():
    op = weave.exposure(5, 3, 2 / 3)
    np.testing.assert_allclose(op.sum(1), 1)
    np.testing.assert_allclose(op[1, 2:5], [0.25, 0.50, 0.25])
    # Missing exterior tap drops out. Renormalize the remaining 1/2 and 1/4.
    np.testing.assert_allclose(op[0, :2], [2 / 3, 1 / 3])
    reference, _, _, _ = weave_trial.scene(227, "smooth")
    im = reference.image
    points = im.index_to_patient(np.array([[12, 12, 4]]))
    crop = weave_build.crop(im, points)
    np.testing.assert_allclose(crop.affine, im.affine)
    np.testing.assert_array_equal(crop.data, im.data)


def test_common_grid_sparse_ray_mass_and_adjoint():
    _, other, truth, _ = weave_trial.scene(227, "smooth")
    blocks = list(weave.rays(other, truth.affine, truth.shape, 256))
    assert len(blocks) > 1
    rng = np.random.default_rng(3)
    x = rng.normal(size=truth.data.size)
    for op, y in blocks:
        assert np.all(op.data >= 0)
        np.testing.assert_allclose(op.sum(1).A1, 1, atol=2.0e-6)
        probe = rng.normal(size=len(y))
        assert (op @ x) @ probe == pytest.approx(x @ (op.T @ probe), abs=1.0e-9)


def test_omitted_pixels_have_no_effect_including_contrast_fit():
    ref, other, _, _ = weave_trial.scene(399, "gain")
    a = weave.reconstruct(ref, [other], hidden=(4,))
    assert a.support.any()
    pixels = ref.image.data.copy()
    pixels[:, :, 4] = 1.0e10
    b = weave.reconstruct(replace(ref, image=ref.image.with_data(pixels)), [other], hidden=(4,))
    np.testing.assert_array_equal(a.fused, b.fused)
    np.testing.assert_array_equal(a.prediction, b.prediction)
    for hidden in [(0,), (8,), (-1,), (0.5,)]:
        with pytest.raises(ValueError, match="bracketing"):
            weave.reconstruct(ref, [other], hidden=hidden)


def test_mismatched_translation_and_parallel_views_are_excluded():
    ref, other, _, _ = weave_trial.scene(7481, "displaced")
    guard = weave.reconstruct(ref, [other, ref])
    assert not guard.support.any()
    np.testing.assert_array_equal(guard.fused, weave.reconstruct(ref, []).fused)
    opposite = replace(other, image=other.image.with_data(1 - other.image.data))
    assert not weave.reconstruct(ref, [opposite]).support.any()
