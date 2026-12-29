"""Numerical identities and anti-leakage checks on invented arrays only."""

import csv
import shutil
from pathlib import Path
from types import SimpleNamespace

import compare_weak as trial
import numpy as np
import pytest
from elastic import Evidence, Slab
from inputs import FIT
from publish_shell import check_weak, jump_point
from scipy.sparse import diags
from scipy.special import ndtr
from weak_surface import (
    GRID,
    Estimate,
    coherent,
    diffuse,
    estimate,
    moments,
    native,
    project,
    transport,
    uncertainty,
)

from trasluz.core.volume import Volume
from trasluz.mesh import TriangleMesh

RESULTS = Path(__file__).resolve().parent / "weak-results"


def test_profile_matches_direct_weighted_elimination():
    s, t = (v.reshape(1, -1) for v in np.meshgrid(np.arange(-8, 9) * 0.5, np.arange(-4, 5) * 0.5))
    h = ndtr((s - 0.6) / 0.5)
    y = 2 * h + 50 + 1.7 * s - 0.2 * t

    def scores(y):
        return project(s, t, y, s, np.ones_like(s, bool), np.array([0.5]), 1.0)[0]

    root = np.exp(-0.25 * (t.ravel() / 1.85) ** 2)
    x = np.column_stack((np.ones(s.size), s.ravel(), t.ravel())) * root[:, None]
    q = np.linalg.qr(x)[0]
    p = np.eye(len(root)) - q @ q.T
    d = p @ (root[:, None] * ndtr((s.T - GRID) / 0.5))
    expected = (root * y.ravel()) @ (d / np.linalg.norm(d, axis=0))
    np.testing.assert_allclose(scores(y), expected, atol=2e-10)
    np.testing.assert_allclose(scores(35 - 2 * s - 3 * t - y), -expected, atol=2e-10)
    assert GRID[np.argmax(scores(y))] == pytest.approx(0.6)
    np.testing.assert_allclose(scores(22 + 5 * s + 2 * t), 0, atol=2e-10)


def test_only_native_plane_and_complete_field_contribute():
    s = (np.arange(47) - 23) * 0.5
    data = np.broadcast_to((20 + ndtr((s - 0.6) / 0.4))[:, None, None], (47, 45, 5)).copy()
    image = Volume(data, np.diag([0.5, 0.5, 3, 1]))
    view = Slab(image, 2, 1, 1)
    x = SimpleNamespace(
        points=image.index_to_patient([[23, 22, 2], [23, 22, 2.49], [0, 1, 2], [23, 22, 2]])
    )
    n = np.array([[1.0, 0, 0]] * 3 + [[0, 0, 1]])

    def get(fixed):
        return native(view, x, n, np.zeros(4), np.full(4, fixed))

    result = get(False)
    assert GRID[np.argmax(result[0])] == pytest.approx(0.6)
    assert not result[1:].any()
    data[:, :, :2] = 300
    data[:, :, 3:] = -300
    np.testing.assert_array_equal(get(False), result)
    assert not get(True).any()


def test_walk_conserves_constants_and_cannot_cross_locks_or_crease():
    n = np.array([[0.0, 0, 1]] * 3 + [[1.0, 0, 0]] * 2)
    pts = np.column_stack((np.arange(5), np.zeros((5, 2))))
    edges = diags([1.0, 1.0], [-1, 1], shape=(5, 5)).tocsr()
    walk, _ = transport(pts, n, edges, np.array([0, 1, 0, 0, 0], bool))
    np.testing.assert_allclose(walk @ np.ones(5), 1)
    np.testing.assert_allclose((walk @ walk).toarray()[:3], np.eye(5)[:3])
    signal = np.broadcast_to(np.linspace(-1, 1, len(GRID)), (5, len(GRID)))
    np.testing.assert_allclose(diffuse(signal, walk, 4), signal, atol=1e-14)
    beta = estimate(np.zeros_like(signal), walk, "stable")
    assert not beta.vote.weight.any() and not beta.polarity.any()
    a, b = moments(signal, 1.5)
    c, d = moments(-signal, 1.5)
    np.testing.assert_array_equal(a, c)
    np.testing.assert_array_equal(b, d)


def votes(sign):
    active = sign != 0
    return Estimate(
        Evidence(np.zeros(len(sign)), active.astype(float)),
        np.full(len(sign), 0.3),
        np.full(len(sign), 0.1),
        sign,
    )


def test_polarity_may_reverse_across_views_but_not_inside_a_patch():
    g = diags([1.0, 1.0], [-1, 1], shape=(28, 28)).tocsr()
    use = np.ones(28, bool)
    a, b = votes(np.ones(28)), votes(-np.ones(28))
    assert coherent(g, [a, b], use).all()
    b.polarity[14:] *= -1
    assert not coherent(g, [a, b], use).any()
    b.polarity[14:] *= -1
    use[10] = False
    assert not coherent(g, [a, b], use).any()
    b.vote.shift[:] = 0.4
    np.testing.assert_allclose(uncertainty([a, b]), np.sqrt(0.3**2 + 0.1**2 + 0.2**2))
    b.vote.shift[:] = 1.0
    np.testing.assert_array_equal(uncertainty([a, b]), 0)


def test_display_replays_weights_and_rejects_modified_support():
    n = 30
    p = np.column_stack((np.arange(n), np.arange(n) % 2, np.zeros(n)))
    mesh = TriangleMesh(p.astype(float), np.array([[i, i + 1, i + 2] for i in range(n - 2)]))
    items = [votes(np.ones(n)) for _ in FIT]
    fields = {
        "x__votes": np.stack([(v.vote.shift, v.vote.weight) for v in items]),
        "x__polarity": np.stack([v.polarity for v in items]),
        "x__spread": np.stack([v.spread for v in items]),
        "x__sensitivity": np.stack([v.sensitivity for v in items]),
        "x__protected": np.zeros(n, bool),
        "x__adjacent": np.ones(n, bool),
        "x__uncertainty": uncertainty(items),
    }
    assert check_weak(mesh, fields, "x")[0].all()
    fields["x__spread"][0, 3] += 0.05
    with pytest.raises(ValueError, match="Inconsistent"):
        check_weak(mesh, fields, "x")


def test_jump_targets_changed_contour_at_pixel_centres():
    a = np.array([[[2.0, 1], [2, 5]]])
    b = np.array([[[3.0, 1], [3, 5]]])
    assert jump_point(a, b, [0.25, 2]) == [0.25, 2.5, 3.5]
    assert jump_point(a, a, [0.25, 2]) is None
    assert jump_point(None, b, [0.25, 2]) is None


def test_table_and_selection_are_bound(tmp_path):
    assert trial.verify(RESULTS) == "stable"
    assert not set(trial.TEST) & set(trial.DEV)
    copy = tmp_path / "repeat"
    shutil.copytree(RESULTS, copy)
    path = copy / "validation.csv"
    with path.open() as stream:
        rows = list(csv.DictReader(stream))
    with pytest.raises(ValueError, match="Incomplete"):
        trial.validate(rows[1:], "stable")
    assert trial.validate(rows[::-1], "stable") == trial.validate(rows, "stable")
    with path.open("a") as f:
        f.write("\n")
    with pytest.raises(ValueError, match="Changed validation"):
        trial.verify(copy)
