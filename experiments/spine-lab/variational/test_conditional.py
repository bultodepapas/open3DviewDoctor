"""No study inputs. Analytical equilibria, exact path extrema and frozen paired trials."""

import csv
import shutil
from pathlib import Path

import numpy as np
import pytest
from compare_conditional import quadrature, select, verify, worst
from conditional import (
    fit,
    minimum,
    path_margins,
    preserve,
    strength,
    supported_components,
    tail_probability,
)
from elastic import Evidence
from inputs import FIT
from publish_shell import check_controls, support_map
from scipy.sparse import csr_matrix, diags

from trasluz.mesh import TriangleMesh

RESULTS = Path(__file__).resolve().parent / "conditional-results"


def triangle(t):
    points = 0.15 * np.array([[0.0, 0, 0], [1 - 2 * t, 0, 0.8 * t], [2 * t, 1 - 2 * t, 0]])
    return TriangleMesh(points, np.array([[0, 1, 2]]))


def test_midpath_sign_loss_rejected_and_backtracked():
    before, end = triangle(0), triangle(1)
    step = end.points - before.points
    # Projected area along the initial normal is (1-2t)^2, including a zero.
    np.testing.assert_allclose(before.area_vectors()[:, 2], end.area_vectors()[:, 2])
    assert path_margins([before], before, step)[0] == pytest.approx(0)
    fixed = preserve([before], before, step)
    assert np.any(fixed) and np.linalg.norm(fixed) < np.linalg.norm(step)
    assert path_margins([before], before, fixed)[0] >= 0.6


def test_projected_area_minimum_between_all_checkpoints():
    # Endpoints and midpoint are positive but the quadratic crosses zero twice.
    def q(t):
        return 4 * (t - 0.31) ** 2 - 0.05

    minimums = minimum(
        np.array([q(0), 1.0, 2.0]), np.array([q(0.5), 2.0, 2.0]), np.array([q(1), 2.0, 2.0])
    )
    np.testing.assert_allclose(minimums, [-0.05, 1.0, 2.0])


def test_conditioning_removes_zero_boundary_bias():
    edges = csr_matrix([[0.0, 1.0, 0.0], [1.0, 0.0, 1.0], [0.0, 1.0, 0.0]])
    free = np.array([False, True, False])
    parent = np.full(3, 0.4)
    votes = [Evidence(parent.copy(), np.ones(3))] * 2
    np.testing.assert_array_equal(fit(edges, votes, free, parent, np.zeros(3), 0.22), parent)
    changed = fit(edges, votes, free, np.zeros(3), np.zeros(3), 0.12)
    np.testing.assert_allclose(changed, [0, 0.12, 0])


def test_huber_saturates_and_control_rank_shrinks():
    edges = csr_matrix((1, 1))

    def solve(shift, risk):
        votes = [Evidence(np.array([d]), np.ones(1)) for d in (0.0, 0.0, shift)]
        return fit(edges, votes, np.ones(1, bool), np.zeros(1), np.array([risk]), 0.22)[0]

    # Two quadratic terms, a saturated slope and the parent penalty.
    assert solve(0.5, 0) == pytest.approx(0.2 / 2.095, abs=1e-7)
    assert solve(0.5, 0) == pytest.approx(solve(1.1, 0))
    assert solve(0.5, 0.15) < solve(0.5, 0)


def test_ties_missing_controls_and_view_disagreement():
    a = Evidence(np.array([0.0, 0.0]), np.ones(2))
    b = Evidence(np.array([0.1, 0.61]), np.ones(2))
    assert strength([a, b])[0] < strength([a, a])[0]
    assert strength([a, b])[1] == 0
    np.testing.assert_allclose(
        tail_probability(np.array([0, 1, 1]), np.array([0, 1, 2])), [1, 0.75, 0.25]
    )
    np.testing.assert_array_equal(tail_probability(np.array([]), a.shift), np.ones(2))
    with pytest.raises(ValueError):
        tail_probability(np.array([np.nan]), a.shift)


def test_connected_evidence_and_display_class():
    edges = diags([1.0, 1.0], [-1, 1], shape=(11, 11), format="csr")
    mask = np.arange(11) != 6
    np.testing.assert_array_equal(supported_components(edges, mask), np.arange(11) < 6)
    votes = np.zeros((len(FIT), 2, 3))
    votes[:2, 1] = 1
    protected = np.zeros(3, bool)
    adjacent = ~protected
    rank = tail_probability(np.zeros(9), np.full(3, 2.0))
    np.testing.assert_allclose(rank, 0.1)
    checked = check_controls(triangle(0), votes, protected, adjacent, np.zeros(9), rank)
    assert not checked.any()
    np.testing.assert_array_equal(
        support_map(votes, protected, checked, adjacent, checked), [5, 5, 5]
    )
    with pytest.raises(ValueError, match="ranks"):
        check_controls(triangle(0), votes, protected, adjacent, np.zeros(9), rank * 2)


def test_exact_tail_mass_and_second_order_rule():
    assert worst(np.array([2.0, 1.0, 0.0]), np.array([0.02, 0.08, 0.90])) == pytest.approx(1.4)
    points = quadrature(triangle(0)) / 0.15
    assert np.mean(points[:, 0] ** 2) == pytest.approx(1 / 6)
    assert np.mean(points[:, 0] * points[:, 1]) == pytest.approx(1 / 12)


def test_trial_cannot_switch_on_challenge_or_rebind_validation(tmp_path):
    assert verify(RESULTS) == "rank"
    with (RESULTS / "validation.csv").open() as f, pytest.raises(ValueError, match="Unmatched"):
        select(list(csv.DictReader(f)))
    for path in RESULTS.iterdir():
        if path.is_file():
            shutil.copyfile(path, tmp_path / path.name)
    with (tmp_path / "validation.csv").open("a") as f:
        f.write("\n")
    with pytest.raises(ValueError, match="Stale"):
        verify(tmp_path)


def test_reverse_points_are_independent_of_candidate():
    from reverse_check import boundary

    points = boundary(lambda x: np.linalg.norm(x, axis=1) - 4, count=128)
    assert points.shape == (128, 3)
    np.testing.assert_allclose(np.linalg.norm(points, axis=1), 4, atol=1e-8, rtol=0)
    with pytest.raises(ValueError, match="bracket"):
        boundary(lambda x: np.ones(len(x)), count=12)
