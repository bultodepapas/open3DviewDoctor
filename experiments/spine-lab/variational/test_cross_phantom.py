"""Check the synthetic fields and acquisition geometry independently of any estimator."""

import cross_phantom as phantom
import numpy as np
import pytest
from scipy.special import ndtr


def test_paired_scenes_and_native_grids():
    cases = {}
    for name, views, points, normals, truth in phantom.scenes(415, n=8):
        assert points.shape == normals.shape == (8, 3)
        np.testing.assert_array_equal(normals, np.tile([1, 0, 0], (8, 1)))
        assert len(views) == 3
        for index, view in enumerate(views):
            image = view.image
            assert np.isfinite(image.data).all()
            assert 2.5 == view.thickness <= image.spacing[2] <= 3.4
            np.testing.assert_allclose(image.direction.T @ image.direction, np.eye(3), atol=1e-12)
            q = image.patient_to_index(points)
            assert np.all(q[:, 2] >= 1) and np.all(q[:, 2] <= image.shape[2] - 2)
            if index == 0:
                np.testing.assert_allclose(q[:, 2], image.shape[2] // 2)
                np.testing.assert_allclose(image.direction[:, 2], [0, 0, 1])
            elif index == 1:
                np.testing.assert_allclose(image.direction[:, 2], [0, 1, 0], atol=1e-12)
            else:
                assert np.all(image.direction[1:, 2] > 0.5)
            if name == "blank":
                assert view.noise == 0 and np.all(image.data == 120)
            if name == "noise":
                assert image.data.std() == pytest.approx(view.noise, rel=0.03)
        if name == "smooth":
            anchors, target = points, truth
            assert truth.shape == (8,) and np.max(np.abs(truth)) <= 1.15
        np.testing.assert_array_equal(points, anchors)
        np.testing.assert_array_equal(truth, target if name in phantom.SIGNAL else None)
        cases[name] = views
    assert tuple(cases) == phantom.SIGNAL + phantom.NULL
    for i, view in enumerate(cases["smooth"]):
        shifted = cases["offset"][i].image.data
        if i < 2:
            np.testing.assert_array_equal(shifted, view.image.data)
        else:
            assert np.max(view.image.data - shifted) > 20
        assert cases["blur"][i].noise > view.noise


@pytest.mark.parametrize("index,polarity", [(0, 1), (1, -1), (2, 1)])
def test_physical_slab_average_and_signed_offsets(index, polarity):
    # The plane slopes along the slice normal only. In-plane row blur has no effect.
    points = np.array([[0.0, 0.0, 0.0]])
    background = phantom._render(33, index, "noise", points, None)
    axis = background.image.direction[:, 2]
    params = np.array([0.27, 0.3 * axis[1], 0.3 * axis[2], -1, 0.6, 0.2])[:, None, None, None]
    for name in phantom.SIGNAL:
        np.testing.assert_allclose(phantom._surface(name, 0, 0, params), 0.27)
    view = phantom._render(33, index, "smooth", points, params)
    image = view.image
    xyz = image.index_to_patient(np.indices(image.shape).reshape(3, -1).T)
    distance = xyz[:, 0] - 0.27 - 0.3 * (xyz @ axis)
    depths = np.linspace(-1.25, 1.25, 9)
    midpoints = (depths[1:] + depths[:-1]) / 2
    expected = ndtr((distance[:, None] - 0.3 * midpoints) / 0.36).mean(axis=1)
    observed = (image.data - background.image.data) / (polarity * view.scale)
    np.testing.assert_allclose(observed.ravel(), expected, atol=5e-7)
