"""Synthetic checks on slice integration, native pixel support and bounded margin edits."""

import margins
import numpy as np
import pytest
from elastic import BOUND, Slab
from margin_reader import box_step, read
from scipy.sparse import diags
from scipy.special import ndtr

from trasluz.core.volume import Volume
from trasluz.mesh import TriangleMesh


def integrate(x, b, a):
    nodes, weights = np.polynomial.legendre.leggauss(64)
    return ndtr((x[..., None] + a * nodes) / b) @ (weights / 2)


@pytest.mark.parametrize("a", [0.0, 1e-9, 0.6, 1.8])
def test_slice_average_matches_quadrature(a):
    x = np.linspace(-5, 5, 101)
    np.testing.assert_allclose(box_step(x, 0.35, a), integrate(x, 0.35, a), atol=1e-13, rtol=0)
    with pytest.raises(ValueError, match="blur"):
        box_step(x, 0, a)


def slab(amplitude=20.0, *, oblique=False):
    # In both orientations the projected horizontal pitch is 0.5 mm.
    s = (np.arange(45) - 22) * 0.5
    t = (np.arange(39) - 19) * 0.5
    edge = integrate(s - 0.5, 0.4, 0.6 if oblique else 0)
    signal = amplitude * edge if amplitude else 5 * s
    plane = 120 + signal[:, None] + 1.5 * t
    data = np.repeat(plane[:, :, None], 5, axis=2)
    affine = np.diag([0.625 if oblique else 0.5, 0.5, 3, 1])
    return Slab(Volume(data, affine), 2, 20, 1)


def centre(view, normal=(1.0, 0, 0)):
    point = view.image.index_to_patient([[22, 19, 2]])
    return read(view, point, np.array([normal]), np.zeros(1), np.zeros(1, bool))


def test_signed_contrast_and_oblique_thickness():
    raw = np.stack([centre(slab(20)), centre(slab(-20))])
    np.testing.assert_allclose(raw[..., 0], 0.5, atol=1e-6)
    np.testing.assert_allclose(raw[:, 0, :, 1], [[20, 20], [-20, -20]], atol=1e-9)
    np.testing.assert_allclose(raw[..., -1], 1)
    assert margins.evidence(raw, "joint")[1].all()
    oblique = centre(slab(oblique=True), (0.8, 0, 0.6))
    np.testing.assert_allclose(oblique[0, :, 0], 0.5, atol=0.001)
    np.testing.assert_allclose(oblique[0, 0, 1:3], [20, 1], atol=1e-9)


def test_ramp_and_contradictory_outer_pixels_fail_independently():
    view = slab()
    clean = centre(view)
    view.image.data[30:, :, :] -= 20  # Only the far flank changes, outside the fit.
    decoy = centre(view)
    np.testing.assert_array_equal(decoy[..., :-1], clean[..., :-1])
    np.testing.assert_allclose(decoy[..., -1], 0, atol=1e-12)
    ramp = centre(slab(0))
    np.testing.assert_allclose(ramp[..., 5], 0, atol=1e-10)
    _, valid = margins.evidence(np.stack([clean, decoy, ramp]), "joint")
    np.testing.assert_array_equal(valid[:, 0], [True, False, False])


def test_gap_lock_projection_and_missing_flank_abstain():
    view = slab()
    points = view.image.index_to_patient(
        [[22, 19, 2.2], [22, 19, 2.4], [22, 19, 2], [22, 19, 2], [9, 19, 2]]
    )
    normals = np.array([[1.0, 0, 0]] * 5)
    normals[3] = [0, 0, 1]
    blocked = np.array([False, False, True, False, False])

    def sample():
        return read(view, points, normals, np.zeros(5), blocked)

    before = sample()
    assert before[0].any() and not before[1:].any()
    view.image.data[:, :, [1, 3]] = -1000
    np.testing.assert_array_equal(sample(), before)


def fits():
    # Three series, 37 vertices, two slice profiles, seven fit statistics.
    return np.tile([0.22, 9, 0.9, 0.05, 0.08, 8, 1], (3, 37, 2, 1))


def bounds(raw, *, dual=None, anchor=0.0, method="joint"):
    n = raw.shape[1]
    edges = diags([0.2, 0.2], [-1, 1], shape=(n, n), format="csr")
    if dual is None:
        dual = np.zeros(raw.shape[:2], bool)
    return margins.limits(edges, raw, method, np.zeros(n, bool), np.full(n, anchor), dual)[-3:]


def test_distinct_series_required_and_contradiction_vetoes_joint_motion():
    raw = fits()
    assert bounds(raw)[0][1:-1].all()
    raw[2, :, :, 0] = -0.1  # Within the pooling tolerance, but reverses direction.
    assert not bounds(raw)[0].any()
    raw[2] = 0
    assert bounds(raw)[0][1:-1].all()
    raw[1] = 0
    assert not bounds(raw)[0].any()
    with pytest.raises(ValueError, match="fits"):
        margins.evidence(raw[:1], "joint")


def test_large_disagreement_and_small_components_veto_all_candidate_rules():
    raw = fits()
    raw[2, :, :, 0] = -0.45
    for method in margins.RULES:
        assert not bounds(raw, method=method)[0].any()
    raw = fits()
    # The endpoints of a chain have just one neighbour, leaving 13 or 14 sites.
    for method in margins.RULES:
        assert not bounds(raw[:, :15], method=method)[0].any()
        assert bounds(raw[:, :16], method=method)[0].sum() == 14


def test_shrinkage_includes_both_profile_disagreement_and_location_uncertainty():
    raw = fits()
    raw[..., 0] = [0.04, 0.16]
    for method, factor in margins.SHRINK.items():
        _, lo, hi = bounds(raw, method=method)
        np.testing.assert_array_equal(lo, 0)
        np.testing.assert_allclose(hi[1:-1], 0.1 - factor * np.hypot(0.06, 0.08))


def test_profiles_cannot_disagree_in_polarity_or_location():
    raw = fits()
    raw[0, :, 1, 0] += 0.21
    raw[1, :, 1, 1] *= -1
    assert margins.evidence(raw, "box")[1].all()
    votes, valid = margins.evidence(raw, "joint")
    assert valid[2].all() and not valid[:2].any()
    assert not votes[0].weight.any() and not votes[1].weight.any()
    assert not bounds(raw)[0].any()


def test_dual_veto_counts_distinct_neighbours_across_views():
    raw = fits()
    dual = np.zeros(raw.shape[:2], bool)
    dual[:, 17] = True
    allowed, _, _ = bounds(raw, dual=dual)
    assert not allowed[17] and allowed[18]
    dual[1, 19] = True
    allowed, lo, hi = bounds(raw, dual=dual)
    assert not allowed[17:20].any() and allowed[16] and allowed[20]
    assert not lo[~allowed].any() and not hi[~allowed].any()


@pytest.mark.parametrize("sign", [-1, 1])
def test_common_interval_respects_nearest_profile_and_origin_limit(sign):
    raw = fits()
    raw[1, 18, 1, 0] = 0.06
    raw[..., 0] *= sign
    _, lo, hi = bounds(raw)
    np.testing.assert_allclose((lo + hi)[[17, 18]], sign * np.array([margins.CAP, 0.06]))
    _, lo, hi = bounds(raw, anchor=sign * (BOUND - 0.02))
    np.testing.assert_allclose((lo + hi)[1:-1], sign * 0.0195)


def test_read_from_current_surface_and_verify_normal_motion():
    j, i = np.mgrid[:5, :5]
    points = np.column_stack((np.full(25, 11.0), 8 + i.ravel() / 2, 3 * j.ravel()))
    triangles = []
    for k in (5 * j[:-1, :-1] + i[:-1, :-1]).ravel():
        triangles.extend(((k, k + 1, k + 6), (k, k + 6, k + 5)))
    refs = tuple(TriangleMesh(points - [d, 0, 0], np.array(triangles)) for d in (0.2, 0))
    blocked = np.arange(25) == 12
    raw, dual = margins.sample(refs, [slab(), slab(-20)], blocked)
    np.testing.assert_allclose(raw[:, ~blocked, :, 0], 0.5, atol=1e-6)
    decision = margins.edit(refs, raw, "joint", blocked, dual)
    assert decision.step[6, 0] > 0 and not decision.step[blocked].any()
    margins.verify(refs, decision, decision.step)
    bad = decision.step.copy()
    bad[6, 1] = 0.01
    with pytest.raises(ValueError, match="motion"):
        margins.verify(refs, decision, bad)
    # The very same parent cannot advance on one step and one pure ramp.
    replacement, dual = margins.sample(refs, [slab(), slab(0)], blocked)
    assert not margins.edit(refs, replacement, "joint", blocked, dual).step.any()
