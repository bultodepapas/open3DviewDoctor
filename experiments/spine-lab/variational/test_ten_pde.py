"""Synthetic operator checks independent of acquisition and model selection."""

from types import SimpleNamespace

import numpy as np
import pytest
import ten_pde as pde


def _problem(u, target):
    u.setflags(write=False)
    return SimpleNamespace(
        pilot=u,
        spacing=np.array([1.6, 0.8, 1.0]),
        bound=1.0,
        sigma=0.025,
        gradient=lambda x: x - target,
    )


def test_discrete_adjoint_pairs_with_unequal_pitches_and_free_faces():
    rng = np.random.default_rng(32)
    u = rng.normal(size=(6, 7, 8))
    w = rng.normal(size=(3, *u.shape))
    q = rng.normal(size=(6, *u.shape))
    scale = pde._scale(_problem(u, 0))
    assert np.vdot(pde._grad(u, scale), w) == pytest.approx(np.vdot(u, pde._adjoint(w, scale)))
    assert np.vdot(pde._strain(w, scale), q) == pytest.approx(
        np.vdot(w, pde._strain_adjoint(q, scale))
    )


def test_strain_annihilates_rotation_in_the_interior():
    x, y, z = np.indices((8, 7, 6), dtype=float)
    scale = np.array([2, 1, 0.5])
    w = np.stack([-z / scale[2], y * 0, x / scale[0]])
    np.testing.assert_array_equal(pde._strain(w, scale)[:, :-1, :-1, :-1], 0)


def test_oblique_rank_one_conductivity():
    x, y, _ = np.indices((15, 15, 15), dtype=float)
    tensor = pde._conductivity((x + y) / 30, np.ones(3), 0.01)[:, :, 7, 7, 7]
    normal = np.array([1, 1, 0])
    tangent = np.array([1, -1, 0])
    attenuation = (0.01**2 / (2 / 30**2 + 0.01**2)) ** 2
    np.testing.assert_allclose(tensor @ normal, attenuation * normal)
    np.testing.assert_allclose(tensor @ tangent, tangent)
    np.testing.assert_allclose(tensor[:, 2], [0, 0, 1])


@pytest.mark.parametrize("model", pde.MODELS.values())
def test_constant_fixed_point_and_fidelity_response(model):
    u = np.full((9, 12, 8), 0.4, dtype="f")
    np.testing.assert_array_equal(model(_problem(u, u)), u)
    shifted = model(_problem(u, u + 0.1))
    assert np.all((shifted > u) & (shifted <= u + 0.1))


@pytest.mark.parametrize("model", pde.MODELS.values())
def test_finite_bounded_repeatable_and_nonmutating(model):
    u = np.random.default_rng(782).uniform(-0.08, 1.08, (8, 7, 6)).astype("f")
    p = _problem(u, u)
    out = model(p)
    assert out.shape == u.shape and out.dtype == u.dtype
    assert np.all((out >= -0.08) & (out <= 1.08))
    assert not np.shares_memory(out, u)
    assert not np.array_equal(out, u)
    np.testing.assert_array_equal(out, model(p))
