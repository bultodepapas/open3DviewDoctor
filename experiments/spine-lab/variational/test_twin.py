"""Paired-veto invariants, archived decisions, seed comparison and negative controls."""

import base64
import json

import compare_twin as trial
import margins
import numpy as np
import pytest
import twin
import twin_report
import twin_stress
from publish_shell import check_margin, paired_views, rejected_sites
from scipy.sparse import diags
from test_companion import fixture as prior_inputs

from trasluz.core.volume import Volume
from trasluz.mesh import TriangleMesh


def inputs():
    refs, raw, dual, extra, _, fixed = prior_inputs()
    active = twin.readings(raw, dual, extra, fixed)[-1]
    test = np.zeros((*active.shape, 6))
    test[active] = [-2, -3, 0.61, -0.59, 0.113, 0.04]
    return refs, raw, dual, extra, test, "detail", fixed


def test_two_views_same_order_positive_and_enough_total_support():
    test = np.zeros((4, 6, 6))
    active = np.ones(test.shape[:2], bool)
    # Single strong view, incompatible signs, subthreshold, at threshold,
    # two orders with one clear winner, tie between three acquisitions.
    test[0, :, :2] = [[99, 0], [9, 0], [2.99, 0], [4, 0], [4, 1], [0, 4]]
    test[1, :, :2] = [[0, 0], [0, 9], [3, 0], [2, 0], [3, 3], [0, 4]]
    test[2, 4:, :2] = [[1, 6], [0, 4]]
    np.testing.assert_allclose(twin.strength(test, active), [0, 0, 5.99, 6, 9, 8])
    grant = paired_views(test, active, "detail")
    np.testing.assert_array_equal(grant.sum(0), [0, 0, 0, 2, 2, 2])
    np.testing.assert_array_equal(grant[:, 4], [False, True, True, False])
    np.testing.assert_array_equal(grant.any(0), twin.lock(test[::-1], active[::-1], "detail"))
    active[0, 0] = False
    with pytest.raises(ValueError, match="Invalid paired"):
        twin.lock(test, active, "detail")


def test_uncertainty_can_only_reduce_a_local_request_and_missing_fits_fail_closed():
    args = inputs()
    first = twin.edit(*args)
    assert first.allowed[40]
    test = args[4]
    test[:, 40, 5] = 0.4
    second = twin.edit(*args)
    assert not second.allowed[40] and not second.step[40].any()
    margins.verify(args[0], second, second.step)
    test[1, 40] = 0
    with pytest.raises(ValueError, match="Missing paired"):
        twin.edit(*args)


def test_no_transfer_from_ineligible_or_perpendicular_neighbours():
    graph = diags([np.ones(3)] * 2, [-1, 1], shape=(4, 4)).tocsr()
    n = np.eye(3)[[0, 0, 0, 1]]
    y = np.array([0.24, -0.35, 0.41, -0.2])
    confidence = np.array([1.0, 0.0, 1.0, 1.0])
    smooth = twin.regularize(graph, n, confidence, y, np.zeros_like(y), 0.74)
    np.testing.assert_allclose(smooth[confidence > 0], y[confidence > 0])
    eps = 2 * np.spacing(np.max(np.abs(y)))
    assert np.min(y) - eps <= smooth.min() <= smooth.max() <= np.max(y) + eps


def test_competing_site_and_viewer_use_the_same_two_acquisitions():
    refs, raw, dual, extra, test, method, fixed = inputs()
    test[:2, 40, 0] = 3.2
    args = refs, raw, dual, extra, test, method, fixed
    edit = twin.edit(*args)
    assert twin.edit(*args, guard=False).allowed[40]
    assert not edit.allowed[40] and not edit.step[40].any()
    mesh = refs[-1]
    after = TriangleMesh(mesh.points + edit.step, mesh.triangles)
    fields = {
        "a__origin": refs[0].points,
        "a__profiles": raw,
        "a__dual": dual,
        "a__extra": extra,
        "a__test": test,
        "a__protected": fixed,
        "a__shell": edit.step,
        "a__votes": np.stack([(v.shift, v.weight) for v in edit.votes]),
        **{
            "a__" + k: getattr(edit, k)
            for k in ("lower", "upper", "adjacent", "allowed", "support")
        },
    }
    markers = []
    ok, layer = check_margin(mesh, after, fields, "a", method, markers, True)
    color = np.frombuffer(base64.b64decode(layer), dtype="u1")
    assert color[40] == 2 and np.array_equal(ok, color == 3)
    group = {"slices": [{"number": 2, "after": ["visible"]}]}
    image = Volume(np.zeros((20, 26, 3)), np.diag([0.5, 1.0, 3.0, 1.0]))
    for i in range(len(raw)):
        sites = rejected_sites(group, image, 2.0, i, markers)
        assert len(sites) == int(i < 2)
        if sites:
            site = sites[0]
            assert site["vertex"] == 40 and site["thin"] and site["sources"] == [0, 1]
    test[0, 40, 0] = -2
    with pytest.raises(ValueError, match="Inconsistent"):
        check_margin(mesh, after, fields, "a", method, [], True)


def test_held_out_evidence_and_incomplete_or_moving_controls():
    path = twin_report.FOLDER
    method = trial.verify(path)
    rows = trial.read(path / "validation.csv")
    assert trial.quiet(trial.checked(rows, method), method)
    with pytest.raises(ValueError, match="Incomplete"):
        trial.checked(rows[:-1], method)
    row = next(r for r in rows if r["case"] == "dimming" and r["method"] == method)
    row["peak"] = 0.01
    with pytest.raises(ValueError, match="Motion"):
        trial.validate(rows, method)


def test_stress_receipt_and_offline_page_reproduce():
    path = twin_report.FOLDER
    result = json.loads((path / "stress.json").read_bytes())
    assert twin_stress.run(result["method"]) == result
    assert twin_report.render() == (path / "estadisticas.html").read_text()
