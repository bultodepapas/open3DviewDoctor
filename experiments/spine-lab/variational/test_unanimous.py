"""Independent interval, numerical and reproducibility checks. No study inputs."""

import csv
import shutil
from types import SimpleNamespace

import compare_unanimous as trial
import numpy as np
import pytest
import unanimous
from elastic import Evidence
from scipy.sparse import diags
from weak_report import render

from trasluz.mesh import TriangleMesh

RESULTS = trial.HERE / "unanimous-results"


def test_intersection_all_active_cap_straddling_and_third_veto():
    a = np.array([0.7, -0.8, -0.2, 0.3, 0.8, 1.0, 0.22])
    b = np.array([0.8, -0.7, 0.1, 0.4, 0.9, 0.99, 0.11])
    c = np.array([0.7, -0.8, 0.0, -0.1, -0.4, 0.9, 0.08])
    votes = [Evidence(v, np.ones_like(v)) for v in (a, b, c)]
    prior = np.array([0.0, 0.0, 0.0, 0.0, 0.0, 0.78, 0.0])
    lo, hi = unanimous.interval(votes, prior)
    np.testing.assert_allclose(lo, [0, -0.14, 0, 0, 0, 0, 0])
    np.testing.assert_allclose(hi, [0.14, 0, 0, 0, 0, 0.0195, 0.08])
    votes[2].weight[3] = 0
    assert unanimous.interval(votes, prior)[1][3] == 0.14
    votes[1].weight[3] = 0
    assert unanimous.interval(votes, prior)[1][3] == 0
    c[0] = np.nan
    with pytest.raises(ValueError, match="vote"):
        unanimous.interval(votes, prior)


def test_random_permutations_reflection_and_monotone_residuals():
    rng = np.random.default_rng(9153)
    prior = rng.uniform(-0.799, 0.799, 500)
    targets = prior + rng.normal(0, 0.18, (4, len(prior)))
    weights = rng.integers(0, 2, targets.shape).astype(float)

    def get(sign):
        return unanimous.interval(
            [Evidence(sign * y, w) for y, w in zip(targets, weights, strict=True)], prior * sign
        )

    lo, hi = get(1)
    a, b = get(-1)
    np.testing.assert_allclose(lo, -b)
    np.testing.assert_allclose(hi, -a)
    targets, weights = targets[::-1], weights[::-1]
    np.testing.assert_allclose(get(1), (lo, hi))
    x = rng.uniform(lo, hi)
    assert np.all(np.abs(x) <= unanimous.CAP)
    assert np.all(np.abs(x + prior) < 0.8)
    assert np.all((np.abs(targets - prior - x) <= np.abs(targets - prior) + 1e-12) | (weights == 0))


def test_constrained_solver_satisfies_complementarity():
    g = diags([1.0, 1.0], [-1, 1], shape=(7, 7)).tocsr()
    lo = np.array([0.0, 0.0, 0.0, 0.0, 0.0, -0.04, 0.0])
    hi = np.array([0.0, 0.14, 0.01, 0.14, 0.0, 0.0, 0.0])
    goal = lo + hi
    x = unanimous.obstacle(g, lo, hi, goal)
    grad = x - goal + 0.18 * (g.sum(axis=1).A1 * x - g @ x)
    np.testing.assert_allclose(np.clip(x - grad, lo, hi), x, atol=1e-8)
    assert x[2] == 0.01 and np.all(x[hi == lo] == 0)
    assert 0 < x[1] < 0.14 and -0.04 < x[5] < 0


def test_area_veto_and_disjointness():
    mesh = TriangleMesh(
        np.array([[0.0, 0, 0], [0, 1, 0], [1, 0, 0], [10, 0, 0], [10, 5, 0], [15, 0, 0]]),
        np.array([[0, 1, 2], [3, 4, 5]]),
    )
    first = np.arange(6) < 3
    assert unanimous.coverage(mesh, first) == pytest.approx(1 / 26)
    edit = SimpleNamespace(allowed=np.zeros(6, bool), step=np.zeros_like(mesh.points))
    step = first[:, None] * np.array([0, 0, 0.1])
    assert not unanimous.combine((mesh,), edit, first, step)[1].any()
    full = ~first
    assert (
        unanimous.combine((mesh,), edit, full, full[:, None] * np.array([0, 0, 0.1]))[0].sum() == 3
    )
    edit.allowed[0] = True
    with pytest.raises(ValueError, match="Overlapping"):
        unanimous.combine((mesh,), edit, first, step)


def test_frozen_validation_and_negative_guard(tmp_path):
    assert trial.verify(RESULTS) == "unanimous"
    with (RESULTS / "validation.csv").open() as f:
        rows = list(csv.DictReader(f))
    row = next(r for r in rows if r["case"] == "shared" and r["method"] == "unanimous")
    row["peak"] = "0.001"
    with pytest.raises(ValueError, match="motion"):
        trial.validate(rows)
    with pytest.raises(ValueError, match="Incomplete"):
        trial.validate(rows[:-1])
    copy = tmp_path / "trial"
    shutil.copytree(RESULTS, copy)
    with (copy / "validation.csv").open("a") as f:
        f.write("\n")
    with pytest.raises(ValueError, match="Changed"):
        trial.verify(copy)


def test_report_is_reproducible():
    assert render() == (RESULTS / "estadisticas.html").read_text()
