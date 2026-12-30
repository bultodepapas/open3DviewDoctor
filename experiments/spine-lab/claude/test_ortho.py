import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ortho_core as oc
import ortho_cross as ox
import ortho_phantom as ph


@pytest.fixture(scope="module")
def session():
    truth, stacks = ph.session(5, motion=0.0, extent=(32.0, 40.0, 28.0))
    small = [oc.deinterpolate(s) for s in stacks]
    grid = oc.grid_on(small[0], (0, 0), np.array(small[0].data.shape[:2]) - 1, 5)
    return truth, stacks, small, grid


def test_zero_filled_planes_return_to_their_sampled_matrix(session):
    _, stacks, small, _ = session
    for shown, kept in zip(stacks, small, strict=True):
        assert kept.data.shape[0] < 0.6 * shown.data.shape[0]
        assert kept.data.shape[1] < 0.6 * shown.data.shape[1]
        back = oc.reinterpolate(kept.data[:, :, 2], shown.data.shape)
        assert np.abs(back - shown.data[:, :, 2]).mean() < 0.004
        # Index zero stays in place and the field of view is unchanged.
        np.testing.assert_allclose(kept.affine[:3, 3], shown.affine[:3, 3])
        np.testing.assert_allclose(
            kept.affine[:3, 0] * kept.data.shape[0], shown.affine[:3, 0] * shown.data.shape[0]
        )


def test_noise_ignores_empty_background():
    rng = np.random.default_rng(0)
    plane = np.zeros((80, 80, 4))
    plane[20:60, 20:60] = 0.5
    noisy = plane + np.where(plane > 0, 0.02, 0.0) * rng.standard_normal(plane.shape)
    assert oc.noise(noisy) == pytest.approx(0.02, rel=0.15)


def test_operators_match_their_transposes(session):
    _, _, small, grid = session
    rng = np.random.default_rng(1)
    for stack in small[:2]:
        block = oc.observe(stack, grid)
        u = rng.standard_normal(grid.size)
        v = rng.standard_normal(block.a.shape[0])
        assert v @ (block.a @ u) == pytest.approx((block.at @ v) @ u, rel=1e-5)
        np.testing.assert_allclose(block.a @ np.ones(grid.size), 1, atol=1e-5)
    g = rng.standard_normal((3, *grid.shape))
    x = rng.standard_normal(grid.size)
    assert (oc.gradient(x, grid.shape) * g).sum() == pytest.approx(oc.divergence_t(g) @ x)


def test_reference_planes_sit_on_lattice_nodes(session):
    _, _, small, grid = session
    block = oc.observe(small[0], grid, degree=0)
    # One column per quadrature point across the slice and no in-plane mixing.
    counts = np.diff(block.a.indptr)
    assert counts.max() <= oc.footprint(small[0], grid).shape[0]
    start = oc.linear_start(small[0], grid)
    predicted = (block.a @ start.ravel()).reshape(-1)
    assert np.abs(predicted - block.y).mean() < 0.02


def test_isotropic_prior_erases_detail_between_planes_and_the_anisotropic_one_keeps_it():
    """A stripe pattern seen on two planes must survive half way between them."""
    n = 32
    stripes = (np.arange(n) % 4 < 2).astype("f")[:, None] * np.ones((1, n), "f")
    data = np.full((n, n, 2), np.nan, "f")
    data[:, :, 0] = stripes
    data[:, :, 1] = stripes
    affine = np.diag([1.0, 1.0, 8.0, 1.0])
    stack = oc.Stack("s", data, affine, 1.0)
    grid = oc.grid_on(stack, (0, 0), (n - 1, n - 1), 8)
    block = oc.observe(stack, grid, sigma=0.01, degree=0)
    middle = grid.shape[2] // 2
    options = {"scale": 0.1, "inner": 400, "tol": 1e-8}
    harmonic = oc.solve([block], grid, **options).x[:, :, middle]
    kept = oc.solve([block], grid, axes=(0.01, 0.01, 1.0), **options).x[:, :, middle]
    assert np.ptp(harmonic[8:24, 16]) < 0.2
    assert np.ptp(kept[8:24, 16]) > 0.8


def test_adding_orthogonal_stacks_reduces_error_against_the_known_scene(session):
    truth, _, small, grid = session
    index = np.stack(np.meshgrid(*[np.arange(s) for s in grid.shape], indexing="ij"), -1)
    world = index.reshape(-1, 3) @ grid.affine[:3, :3].T + grid.affine[:3, 3]
    exact = truth(world).reshape(grid.shape)
    inner = (slice(3, -3), slice(3, -3), slice(6, -6))
    options = {"scale": 0.05, "axes": (0.1, 0.1, 1.0), "inner": 150, "tol": 1e-6}

    def error(stacks):
        blocks = [oc.observe(small[0], grid, degree=0)] + [oc.observe(s, grid) for s in stacks]
        fit = oc.reconstruct(blocks, grid, start=oc.linear_start(small[0], grid), **options)
        return float(np.abs(fit.x - exact)[inner].mean()), blocks

    alone, _ = error([])
    fused, blocks = error(small[1:])
    assert fused < 0.9 * alone
    # The coronal stack was simulated 1.3 times brighter with smooth shading.
    assert float(blocks[1].gain.mean()) == pytest.approx(1.3, rel=0.12)


def test_bars_agree_on_a_consistent_session_and_expose_a_local_change(session):
    _, _, small, _ = session
    pairs = ox.bars(small[0], small[1])
    report = ox.agreement(pairs)
    _, gain = ox.shading(pairs, small[1])
    flat = pairs.copy()
    flat[:, 4] /= gain
    # Smooth shading is the only inconsistency. Its removal leaves thermal noise.
    assert ox.agreement(flat)["correlation"] > 0.99
    assert ox.agreement(flat)["robust_sd"] < 0.02 < report["robust_sd"]
    # Brighten one corner of the coronal stack only.
    altered = small[1].data.copy()
    altered[: altered.shape[0] // 3, : altered.shape[1] // 3] *= 1.6
    changed = oc.Stack("cor", altered, small[1].affine, small[1].thickness)
    pairs2 = ox.bars(small[0], changed)
    scale = ox.disagreement(pairs2, ox.shading(pairs2, changed)[1])
    world = pairs2[:, 5:8]
    index = (world - changed.affine[:3, 3]) @ np.linalg.inv(changed.affine[:3, :3]).T
    inside = (index[:, 0] < altered.shape[0] / 3 - 4) & (index[:, 1] < altered.shape[1] / 3 - 4)
    outside = (index[:, 0] > altered.shape[0] / 3 + 8) | (index[:, 1] > altered.shape[1] / 3 + 8)
    assert np.median(scale(world[inside])) > 2 * np.median(scale(world[outside]))


def test_three_cornered_hat_recovers_independent_variances():
    assert ox.three_cornered(0.05, 0.10, 0.13) == pytest.approx({"a": 0.01, "b": 0.04, "c": 0.09})


def test_registration_recovers_a_small_rigid_motion():
    _truth, stacks = ph.session(9, motion=0.0, extent=(32.0, 40.0, 28.0), shade=0.0)
    small = [oc.deinterpolate(s) for s in stacks]
    grid = oc.grid_on(small[0], (0, 0), np.array(small[0].data.shape[:2]) - 1, 5)
    block = oc.observe(small[0], grid, degree=0)
    field = oc.solve(
        [block],
        grid,
        scale=0.05,
        axes=(0.1, 0.1, 1.0),
        inner=150,
        start=oc.linear_start(small[0], grid),
    ).x
    shift = oc.rigid([0.0, 0.0, 0.0, 0.0, 0.0, 1.2], np.zeros(3))
    moved = small[1].moved(shift)
    correction, before, after, _ = oc.register(moved, grid, field, count=6000)
    assert after < before
    assert (correction @ shift)[2, 3] == pytest.approx(0.0, abs=0.45)


def test_posterior_draws_spread_more_where_no_plane_looks(session):
    _, _, small, grid = session
    block = oc.observe(small[0], grid, degree=0)
    options = {"scale": 0.05, "axes": (0.1, 0.1, 1.0), "inner": 80}
    fit = oc.solve([block], grid, start=oc.linear_start(small[0], grid), **options)
    rng = np.random.default_rng(3)
    draws = np.stack([oc.sample([block], grid, fit, rng, **options) for _ in range(6)])
    spread = draws.std(axis=0).mean(axis=(0, 1))
    extra = (grid.shape[2] - 1 - (small[0].data.shape[2] - 1) * 5) // 2
    centres = extra + 5 * np.arange(small[0].data.shape[2])
    # Plane spacing is 4.4 mm and thickness 4 mm, so only the node between slabs is unseen.
    gaps = (centres[:-1] + centres[1:]) // 2
    assert spread[gaps].mean() > 1.05 * spread[centres].mean()


def test_deviation_model_recovers_its_weights_and_covers():
    pytest.importorskip("nibabel")
    import ortho_build as ob

    rng = np.random.default_rng(4)
    spread = rng.uniform(0.02, 0.08, 60000)
    travel = rng.gamma(1.5, 0.05, 60000)
    sd = np.sqrt(ob.deviation({"spread": 0.6, "travel": 0.3}, spread, travel) ** 2 + 0.015**2)
    run = {"spread": spread, "travel": travel, "noise": 0.015}
    model = ob.spread_model({**run, "error": sd * rng.standard_normal(60000)})
    assert model["spread"] == pytest.approx(0.6, rel=0.15)
    assert model["travel"] == pytest.approx(0.3, rel=0.1)
    assert model["factor"] == pytest.approx(1.0, abs=0.03)
    fresh = ob.check(model, {**run, "error": sd * rng.standard_normal(60000)})
    assert fresh["coverage_90"] == pytest.approx(0.9, abs=0.01)
    assert fresh["rank_correlation"] > 0.2


def test_level_surface_moves_by_deviation_over_slope():
    pytest.importorskip("vtk")
    import ortho_surface as surface

    volume = np.broadcast_to(0.1 * np.arange(20.0), (8, 8, 20)).copy()
    points, faces = surface.level_set(volume, 0.95, min_faces=1)
    assert faces.max() < len(points)
    inner = (np.abs(points[:, :2] - 3.5).max(axis=1) < 2) & (np.abs(points[:, 2] - 9.5) < 2)
    assert inner.sum() > 10
    assert points[inner, 2] == pytest.approx(9.5, abs=1e-4)
    # 0.1 per node at 2 mm per node is a slope of 0.05 per mm.
    moved = surface.positional_sd(volume, np.full(volume.shape, 0.02), (1.0, 1.0, 2.0), points)
    assert moved[inner] == pytest.approx(0.4, rel=1e-3)
