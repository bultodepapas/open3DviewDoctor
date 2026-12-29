"""Ground truth, acquisition and pairing checks without any estimator."""

import numpy as np
import pytest
import synthesis_challenge as challenge


def test_analytic_boundaries_preserved_by_contrast():
    ring = challenge._signal(np.array([0, 2.95, 4.9, 6.85, 8]), 0, 0, True)
    np.testing.assert_allclose(ring[[1, 3]], 0.5)
    assert max(ring[0], ring[4]) < 0.5 < ring[2]
    solid = challenge._signal(np.array([0, 1, 6.1, 7]), 0, 0, False)
    assert 0.5 < solid[0] < solid[1] and solid[2] == 0.5 and solid[3] < 0.5


@pytest.mark.parametrize("kind", ["faint", "texture"])
def test_oblique_view_preserves_first_acquisition(kind):
    ref, others, truth, clean = challenge.scene(193, kind + "_parallel")
    paired, (extra,), twin, target = challenge.scene(193, kind + "_oblique")
    assert others == [] and ref.image.same_grid(paired.image)
    np.testing.assert_array_equal(ref.image.data, paired.image.data)
    np.testing.assert_array_equal(twin, truth)
    np.testing.assert_array_equal(target, clean)
    cosine = ref.image.direction[:, 2] @ extra.image.direction[:, 2]
    assert 0 < abs(cosine) < 0.8
    for slab in [ref, extra]:
        assert 0 < slab.thickness <= slab.image.spacing[2]
        np.testing.assert_allclose(slab.image.index_to_patient([13, 11, 4]), 0, atol=1e-12)
        assert np.isfinite(slab.image.data).all()


@pytest.mark.parametrize("case", challenge.CASES)
def test_truth_and_held_plane_use_physical_coordinates(case):
    ref, _, truth, clean = challenge.scene(47, case)
    assert ref.image.shape == (27, 23, 9)
    assert truth.shape == (25, 27, 23) and clean.shape == (27, 23)
    for target in (truth, clean):
        assert 0 <= target.min() < 0.5 < target.max() <= 1
    inserted = np.arange(25) % 3 != 0
    assert np.linalg.norm(np.gradient(truth), axis=0)[inserted].max() >= 0.12

    field = challenge._phantom(47, case.startswith("faint"))
    i, j = np.indices(clean.shape).reshape(2, -1)
    centres = ref.image.index_to_patient(np.column_stack((i, j, np.full_like(i, 4))))
    for k in [0, 8, 12, 16, 24]:
        xyz = centres + np.array([0, 0, (k - 12) * 1.1])
        np.testing.assert_allclose(truth[k].ravel(), field(xyz), atol=1e-12)

    # Independent composite midpoint integration of the complete central plane.
    offsets = ((np.arange(256) + 0.5) / 256 - 0.5) * ref.thickness
    mean = sum(field(centres + [0, 0, z]) for z in offsets) / len(offsets)
    np.testing.assert_allclose(clean.ravel(), mean, atol=1e-5)
    assert not np.allclose(clean, truth[12])
    assert not np.allclose(clean, ref.image.data[:, :, 4])


def test_reject_unknown_case():
    with pytest.raises(ValueError, match="Unknown"):
        challenge.scene(1, "unavailable")
