"""Inspection geometry, decision replay and binding to complete synthetic tables."""

import shutil

import compare_margin as trial
import margin_report
import margin_sweep
import margins
import numpy as np
import pytest
from inputs import FIT
from margin_trace import trace
from publish_shell import check_margin, jump_point

from trasluz.core.volume import Volume
from trasluz.mesh import TriangleMesh


def test_guide_is_perpendicular_in_physical_coordinates_and_marks_each_crossing():
    pitch = np.array([0.5, 1.5])
    x, y, z = np.mgrid[:64, :40, :3]
    signal = 4000 + x * 0.001 + y * 0.0001 + 0.2 * z
    image = Volume(signal, np.diag([*pitch, 3, 1]))
    after = np.array([[[20.0, 16.0], [44.0, 24.0]]])
    before = after + [0.5, -1 / 6]
    jump = jump_point(before, after, pitch)
    guide = trace(image, 1, jump, before, after)
    v = pitch * guide["vector"]
    t = pitch * (after[0, 1] - after[0, 0])
    assert abs(v @ t) < 1e-12
    assert np.linalg.norm(v) == pytest.approx(0.25)
    assert guide["after"] == 0 and abs(guide["before"]) == pytest.approx(np.sqrt(2))
    np.testing.assert_allclose(guide["center"], [32.5, 20.5])
    assert np.all(np.diff(guide["curves"], axis=0) > 0)
    assert np.ptp(guide["curves"][1]) > 0.8
    assert guide == trace(image, 1, jump, before, after[:, ::-1])


def test_guide_rejects_unobserved_footprints_and_handles_flat_signals():
    image = Volume(np.ones((40, 40, 3)), np.eye(4))
    lines = np.array([[[20, 10], [20, 30]]])
    assert trace(image, 1, None, lines, lines) is None
    assert trace(image, 1, [2, 1.5, 19.5], lines, lines - [19, 0]) is None
    assert trace(image, 1, [1, 20, 20], lines, lines * 0) is None
    guide = trace(image, 1, [1, 20, 20], lines - [15, 0], lines)
    assert guide["before"] is None
    np.testing.assert_array_equal(guide["curves"], np.full((3, 41), 0.5))


def test_display_mask_replays_profiles_and_rejects_changed_decisions():
    y, x = np.mgrid[:6, :6]
    points = np.column_stack((x.ravel(), y.ravel(), np.zeros(36)))
    i = (6 * y + x)[:-1, :-1].ravel()
    mesh = TriangleMesh(
        points, np.vstack([np.column_stack((i, i + 1, i + 7)), np.column_stack((i, i + 7, i + 6))])
    )
    fixed = np.arange(36) == 0
    raw = np.broadcast_to([0.18, 7.0, 0.8, 0.02, 0.05, 5.0, 1.0], (len(FIT), 36, 2, 7)).copy()
    dual = np.zeros(raw.shape[:2], bool)
    dual[0, 6] = True
    result = margins.edit((mesh, mesh), raw, "shrink", fixed, dual)
    assert result.allowed.any() and not result.allowed[[0, 6]].any()
    after = TriangleMesh(points + result.step, mesh.triangles)
    fields = {
        "k__" + k: v
        for k, v in {
            "origin": points,
            "dual": dual,
            "protected": fixed,
            "profiles": raw,
            "shell": result.step,
            "votes": np.stack([(v.shift, v.weight) for v in result.votes]),
            "adjacent": result.adjacent,
            "allowed": result.allowed,
            "lower": result.lower,
            "upper": result.upper,
            "support": result.support,
        }.items()
    }
    ok, layer = check_margin(mesh, after, fields, "k", "shrink")
    assert layer and np.array_equal(ok, result.allowed)
    raw[:, :, 0, 1] *= -1
    with pytest.raises(ValueError, match="Inconsistent"):
        check_margin(mesh, after, fields, "k", "shrink")


def test_frozen_rule_matches_every_row_and_negative_control(tmp_path):
    folder = margin_report.FOLDER
    choice = trial.verify(folder)
    assert choice == "shrink" and set(trial.DEV).isdisjoint(trial.TEST)
    rows = trial.read(folder / "validation.csv")
    with pytest.raises(ValueError, match="Incomplete"):
        trial.validate(rows[1:], choice)
    row = next(r for r in rows if r["case"] == "drift_only" and r["method"] == choice)
    row["peak"] = "0.01"
    with pytest.raises(ValueError, match="Motion on a negative control"):
        trial.validate(rows, choice)
    dest = tmp_path / "experiment"
    shutil.copytree(folder, dest)
    with (dest / "validation.csv").open("a") as stream:
        stream.write("\n")
    with pytest.raises(ValueError, match="Changed"):
        trial.verify(dest)


def test_complete_margin_report_and_sweep():
    data = margin_report.payload()
    assert data["controls"] == 132 and data["active"][-1] == 0
    for item in data["metrics"].values():
        assert np.shape(item["values"]) == (4, 17, 12)
    assert data["metrics"]["plane"]["worse"] == 5
    assert data["metrics"]["harm"]["reference"] == "reuse"
    assert margin_report.render() == (margin_report.FOLDER / "estadisticas.html").read_text()
    assert data["sweep"] == margin_sweep.run()
    sweep = data["sweep"]["cases"]
    assert sweep["clean"]["accepted"] == sweep["invert"]["accepted"] > 0
    assert sweep["ramp"]["accepted"] == 0
