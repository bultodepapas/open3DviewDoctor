"""Evidence isolation, geometric invariants, verification and synthetic image controls."""

import json
from pathlib import Path

import compare_fusion as trial
import fusion
import fusion_bench
import fusion_calibration
import fusion_geometry
import fusion_view
import margins
import numpy as np
import pytest
from elastic import frame
from publish_shell import check_margin
from test_cross import prepared

from trasluz.mesh import TriangleMesh

FOLDER = Path(__file__).parent / "fusion-results"


def test_tangent_leave_one_out_and_robustness():
    args, _, _, _ = prepared()
    mesh = args[0][0]
    graph, normals = frame(mesh)
    points = mesh.points
    signal = np.full(len(points), 0.11)
    valid = np.ones(len(points), bool)
    weights = np.ones(len(points))

    def estimate():
        return fusion_geometry.fit(graph, normals, points, valid, signal, weights)[40]

    first = estimate()
    assert first[2] >= 6
    assert first[0] == pytest.approx(0.11, abs=1e-6)
    signal[40] = 1.55
    np.testing.assert_array_equal(first, estimate())
    signal[39] = 1.45
    assert estimate()[0] == pytest.approx(0.11, abs=0.01)
    valid[:] = False
    valid[39:44] = True
    assert not estimate().any()


def test_geometry_stays_on_its_connected_side_of_a_lock_or_fold():
    args, _, _, _ = prepared()
    mesh = args[0][0]
    graph, n = frame(mesh)
    keep = mesh.points[:, 0] != 4
    x = mesh.points[keep, 0]
    i, j = fusion_geometry.neighbourhood(graph, n, keep).nonzero()
    assert not (i == j).any()
    assert not ((x[i] < 4) & (x[j] > 4)).any()
    x = mesh.points[:, 0]
    n[x > 4] *= -1
    i, j = fusion_geometry.neighbourhood(graph, n, np.ones(len(x), bool)).nonzero()
    assert not ((x[i] <= 4) & (x[j] > 4)).any()


def test_model_bounds_and_interpolation_disagreement():
    args, prior, samples, axes = prepared()
    refs, raw, dual, extra, test, _, fixed = args
    model = fusion.Model(refs, raw, dual, extra, test, fixed, samples, axes)
    edit = model.edit("sharp")
    assert edit.allowed.any()
    assert not (edit.allowed & (~prior.support | fixed)).any()
    margins.verify(refs, edit, edit.step)
    assert (np.abs(edit.lower + edit.upper) <= abs(model.y)).all()
    samples[prior.allowed, 0, 1, 2] = 0.90
    np.testing.assert_allclose(model.auxiliary, fusion.predict(prior, samples))
    model.auxiliary[prior.allowed] = [-1.0, 0.02]
    veto = model.edit("sharp")
    assert (veto.upper <= edit.upper).all()
    assert veto.upper.sum() < edit.upper.sum()
    model.geometric[:] = 0
    assert not model.edit("sharp").step.any()


def test_fusion_evidence_replay_and_tamper_detection():
    args, _, samples, axes = prepared()
    refs, raw, dual, extra, test, _, fixed = args
    model = fusion.Model(refs, raw, dual, extra, test, fixed, samples, axes)
    edit = model.edit("sharp")
    before = refs[-1]
    after = TriangleMesh(before.points + edit.step, before.triangles)
    fields = {
        "a__origin": refs[0].points,
        "a__profiles": raw,
        "a__dual": dual,
        "a__extra": extra,
        "a__test": test,
        "a__protected": fixed,
        "a__shell": edit.step,
        "a__votes": np.stack([(v.shift, v.weight) for v in edit.votes]),
        "a__chart": samples,
        "a__axes": axes,
        **{
            "a__" + key: getattr(model, key).copy() for key in ("geometric", "auxiliary", "context")
        },
        **{
            "a__" + key: getattr(edit, key)
            for key in ("lower", "upper", "allowed", "adjacent", "support")
        },
    }

    def replay():
        return check_margin(before, after, fields, "a", "sharp", [], fusion_mode=True)

    np.testing.assert_array_equal(replay()[0], edit.allowed)
    for key in ("geometric", "auxiliary", "context"):
        fields["a__" + key][40, 0] += 0.01
        with pytest.raises(ValueError, match="Unmatched"):
            replay()
        fields["a__" + key] = getattr(model, key)


def test_equal_grid_interpolation_view():
    native = np.zeros((9, 9, 3))
    fine = np.ones((9, 9, 7))
    args = (fine, fine > 0, [1, 1, 1], 3)
    with pytest.raises(ValueError, match="same grid"):
        fusion_view.render(native, fine, native, *args)
    page = fusion_view.render(native, fine, fine / 2, *args)
    assert "PREVIOUS" in page and "Fusión 16" in page
    assert "compare" in page and "Versión 15" in page and "@@" not in page


def test_archived_hidden_predictions_and_calibration():
    _, sites = fusion_bench.verify(FOLDER)
    assert all(row["accepted"] == 0 for row in sites["rows"] if row["wrong"] is None)
    data = json.loads((FOLDER / "calibration.json").read_bytes())
    assert data["code"] == fusion_calibration.sources()
    assert data["calibration"] == list(fusion_calibration.CALIBRATION)
    assert data["seeds"] == list(fusion_calibration.TEST)
    assert data["multiplier"] == max(data["scores"])
    assert len(data["rows"]) == 5 * len(fusion_calibration.TEST)


def test_mesh_trial_seal_and_negative_controls():
    method = trial.verify(FOLDER)
    assert method in fusion.RULES
    rows = trial.read(FOLDER / "validation.csv")
    row = next(r for r in rows if r["method"] == method and r["case"] == "empty_saddle")
    row["peak"] = "0.001"
    with pytest.raises(ValueError, match="negative control"):
        trial.validate(rows, method)
