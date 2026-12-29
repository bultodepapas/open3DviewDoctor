"""Exact graph identities, directional limits, reproducible trial and local review."""

import shutil

import compare_patch as trial
import numpy as np
import patch_report
import patch_risk as risk
import pytest
from inputs import FIT
from publish_shell import check_patch
from scipy.sparse import csr_matrix, diags

from trasluz.mesh import TriangleMesh


def plane(height=0.0):
    y, x = np.mgrid[:7, :7]
    points = np.column_stack((x.ravel(), y.ravel(), np.broadcast_to(float(height), x.size)))
    faces = []
    for i in range(6):
        for j in range(6):
            a = 7 * i + j
            faces.extend(((a, a + 1, a + 8), (a, a + 8, a + 7)))
    return TriangleMesh(points, np.asarray(faces))


def make(weak=True, offset=0.16, target=0.65):
    refs = (plane(), plane(), plane(offset))
    admitted = np.ones(49, bool)
    fixed = np.zeros(49, bool)
    fixed[:3] = True
    raw = np.ones((len(FIT), 2, 49))
    raw[:, 0] = target
    return refs, raw, admitted, np.full(49, weak), fixed


def test_sparse_preserves_exact_off_diagonal_of_two_dense_walks():
    rng = np.random.default_rng(94)
    a = rng.random((19, 19))
    a = np.triu(a * (a > 0.78), 1)
    a += a.T.copy()
    a[0] = a[:, 0] = 0
    deg = a.sum(axis=1)
    p = 0.72 * a / np.maximum(deg[:, None], 1e-10) + np.diag(np.where(deg > 0, 0.28, 1.0))
    signal = rng.normal(size=(19, 3))
    g = csr_matrix(a)
    for exponent, actual in zip((2, 8), risk.leave_out(g, signal), strict=True):
        power = np.linalg.matrix_power(p, exponent)
        np.fill_diagonal(power, 0)
        np.testing.assert_allclose(actual, power @ signal, atol=1e-13)
        assert not actual[0].any()
    alternative = signal.copy()
    alternative[7] += 1000
    for a, b in zip(risk.leave_out(g, signal), risk.leave_out(g, alternative), strict=True):
        np.testing.assert_allclose(a[7], b[7], atol=1e-12)


def test_edges_never_cross_class_crease_or_fixed_vertex():
    graph = diags([1.0, 1.0], [-1, 1], shape=(7, 7)).tocsr()
    n = np.array([[0.0, 0.0, 1.0]] * 2 + [[1.0, 0.0, 0.0]] * 5)
    g = risk.adjacency(graph, n, np.arange(7) != 5, np.arange(7) < 3)
    assert set(zip(*g.nonzero(), strict=True)) == {(0, 1), (1, 0), (3, 4), (4, 3)}


@pytest.mark.parametrize("weak", [False, True])
def test_direction_monotone_under_reflection_and_all_active_cap(weak):
    a = risk.Patch(*make(weak))
    b = risk.Patch(*make(weak, -0.16, -0.65))
    edit = a.edit("limited")
    assert edit.allowed.any() and not edit.rollback.any()
    assert not edit.step[:3].any()
    assert np.max(edit.step[:, 2]) <= 0.14 + 1e-12 and np.min(edit.step[:, 2]) >= 0
    np.testing.assert_allclose(edit.step, -b.edit("limited").step, atol=1e-9)
    risk.verify(a, edit, edit.step)
    illegal = edit.step.copy()
    illegal[24, 0] = 0.001
    with pytest.raises(ValueError, match="bounded"):
        risk.verify(a, edit, illegal)


def test_weak_retreat_is_limited_to_origin_of_the_last_edit():
    state = risk.Patch(*make(True, 0.009, -0.6))
    edit = state.edit("limited")
    assert edit.rollback.sum() > 0 and not edit.direct.any()
    assert edit.step[:, 2].min() >= -0.009 and edit.step[:, 2].max() <= 0
    risk.verify(state, edit, edit.step)
    state = risk.Patch(*make(True, 0.16, 0.01))
    edit = state.edit("limited")
    assert edit.rollback.any() and edit.step[:, 2].min() >= -0.02
    altered = edit.step.copy()
    altered[24, 2] = -0.03
    with pytest.raises(ValueError, match="bounded"):
        risk.verify(state, edit, altered)


def test_neighbor_estimator_ignores_site_target_but_local_vote_can_veto():
    inputs = make(False)
    x = risk.Patch(*inputs)
    inputs[1][0, 0, 24] = 0.12
    y = risk.Patch(*inputs)
    np.testing.assert_allclose(x.center[24], y.center[24], atol=1e-12)
    assert x.edit("limited").step[24, 2] > 0
    assert not y.edit("limited").step[24].any()
    inputs[1][1, 0, 24] = np.nan
    with pytest.raises(ValueError, match="inputs"):
        risk.Patch(*inputs)


def test_unchanged_locks_recomputed_display_and_corruption():
    refs, raw, admitted, weak, blocked = make()
    state = risk.Patch(refs, raw, admitted, weak, blocked)
    result = state.edit("limited")
    fields = {
        "k__" + suffix: v
        for suffix, v in {
            "origin": refs[0].points,
            "start": refs[1].points,
            "admitted": admitted,
            "votes": raw,
            "protected": blocked,
            "weak": weak,
            "adjacent": state.support,
            "allowed": result.allowed,
            "center": state.center,
            "scatter": state.scatter,
            "upper": result.upper,
            "lower": result.lower,
            "shell": result.step,
            "rollback": result.rollback,
        }.items()
    }
    after = TriangleMesh(refs[-1].points + result.step, refs[-1].triangles)
    ok, layer = check_patch(refs[-1], after, fields, "k", "limited")
    np.testing.assert_array_equal(ok, result.allowed)
    assert layer
    fields["k__center"][18] += 0.0001
    with pytest.raises(ValueError, match="Inconsistent"):
        check_patch(refs[-1], after, fields, "k", "limited")


def test_selection_and_holdout_are_disjoint_and_replayable(tmp_path):
    folder = patch_report.FOLDER
    choice = trial.verify(folder)
    assert choice == "limited" and set(trial.DEV).isdisjoint(trial.TEST)
    rows = trial.read(folder / "validation.csv")
    assert trial.validate(rows[::-1], choice) == trial.validate(rows, choice)
    with pytest.raises(ValueError, match="Incomplete"):
        trial.validate(rows[:-1], choice)
    c = next(r for r in rows if r["case"] == "carrier" and r["method"] == choice)
    c["peak"] = "0.001"
    with pytest.raises(ValueError, match="motion"):
        trial.validate(rows, choice)
    dest = tmp_path / "experiment"
    shutil.copytree(folder, dest)
    with (dest / "development.csv").open("a") as f:
        f.write("\n")
    with pytest.raises(ValueError, match="Changed"):
        trial.verify(dest)


def test_every_matrix_cell_is_in_the_report():
    data = patch_report.payload()
    assert len(data["seeds"]) == 16 and len(data["labels"]) == 15 and data["controls"] == 160
    for item in data["metrics"].values():
        assert np.shape(item["values"]) == (3, 15, 16)
    assert data["metrics"]["mae"]["worse"] == 5
    assert patch_report.render() == (patch_report.FOLDER / "estadisticas.html").read_text()
