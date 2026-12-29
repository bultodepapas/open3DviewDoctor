"""Synthetic equilibrium and end-to-end checks for the robust graph solve."""

import numpy as np
import pytest
from benchmark_shell import acquisitions, shape
from elastic import BOUND, Evidence, preserve_faces, refine
from robust_shell import BOUNDARY, RADIUS, RIDGE, TENSION, solve
from scipy.sparse import csr_matrix
from shell_phantom import analytic_distance, make_case


def test_stationarity_with_active_bounds_and_fixed_neighbours():
    # The first two nodes hit opposite bounds. A weaker conflicting target
    # saturates the Huber derivative. The last two nodes are fixed differently.
    edges = np.array(
        [
            [0, 0, 1, 0, 0, 0],
            [0, 0, 0, 2, 0, 0],
            [1, 0, 0, 2, 1, 0],
            [0, 2, 2, 0, 1, 3],
            [0, 0, 1, 1, 0, 0],
            [0, 0, 0, 3, 0, 0],
        ]
    )
    allowed = np.array([True, True, True, True, False, True])
    d = np.array([1.3, -1.3, 0.25, 1.1, 1.2, -1.2])
    w = np.array([3.0, 3.0, 1.5, 0.45, 1.0, 0.0])
    u = solve(csr_matrix(edges), Evidence(d, w), allowed)
    free = allowed & (w > 0)
    assert not u[~free].any()
    assert u[0] == -u[1] == BOUND - 0.001
    assert abs(u[2] - d[2]) < RADIUS < abs(u[3] - d[3])

    # Differentiate the energy edge by edge, independent of the Jacobi updates.
    gradient = w * np.clip(u - d, -RADIUS, RADIUS) + RIDGE * u
    for i, j in zip(*np.triu(edges).nonzero(), strict=True):
        stiffness = TENSION if free[i] and free[j] else BOUNDARY
        force = stiffness * edges[i, j] * (u[i] - u[j])
        gradient[i] += force
        gradient[j] -= force
    assert gradient[0] < 0 < gradient[1]
    np.testing.assert_allclose(gradient[2:4], 0, atol=1e-7)


def test_coherent_component_and_outlier_influence():
    edges = csr_matrix(np.ones((6, 6)) - np.eye(6))
    allowed = np.ones(6, bool)
    d = np.full(6, 0.45)
    w = np.ones(6)
    u = solve(edges, Evidence(d, w), allowed)
    np.testing.assert_allclose(u, d / (1 + RIDGE), atol=1e-7)
    d[0] = -0.6
    first = solve(edges, Evidence(d, w), allowed)
    assert 0 < first[0] < first[1] < u[1]
    d[0] = -1.3
    np.testing.assert_allclose(solve(edges, Evidence(d, w), allowed), first, atol=1e-7)
    np.testing.assert_allclose(solve(edges, Evidence(-d, w), allowed), -first, atol=1e-7)


def test_isolated_vertex_and_invalid_evidence():
    edges = csr_matrix((2, 2))
    vote = Evidence(np.array([-0.30, np.nan]), np.ones(2))
    u = solve(edges, vote, np.array([True, False]))
    np.testing.assert_allclose(u, [-0.30 / (1 + RIDGE), 0])
    with pytest.raises(ValueError, match="Non-finite"):
        solve(edges, vote, np.ones(2, bool))


def test_opposing_votes_on_short_edges():
    # A fully bipartite graph stresses the slowest alternating Jacobi mode.
    signs = np.repeat([-1, 1], 4)
    edges = csr_matrix(4.9 * (signs[:, None] != signs[None, :]))
    u = solve(edges, Evidence(1.35 * signs, np.full(8, 0.35)), np.ones(8, bool))
    exact = signs * 0.35 * RADIUS / (RIDGE + 2 * TENSION * 4 * 4.9)
    np.testing.assert_allclose(u, exact, atol=1e-7)


@pytest.mark.parametrize("condition", ["clean", "flat"])
def test_phantom_locks_and_known_shape(condition):
    labels, affine, pairs, _ = make_case(17, condition)
    mesh = shape(labels, affine)
    protected = mesh.points[:, 0] < 0
    motion, allowed, _ = refine(mesh, list(acquisitions(pairs)), protected, solver=solve)
    assert not allowed[protected].any() and not motion[~allowed].any()
    if condition == "flat":
        assert not allowed.any()
        return
    assert allowed.any() and np.linalg.norm(motion, axis=1).max() < BOUND
    updated = mesh.points + preserve_faces(mesh, motion)
    np.testing.assert_array_equal(updated[~allowed], mesh.points[~allowed])

    def error(points):
        centres = points[mesh.triangles].mean(axis=1)
        return np.mean(np.abs(analytic_distance(17, centres)))

    assert error(updated) < error(mesh.points)
