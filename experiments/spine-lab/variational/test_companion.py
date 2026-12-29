"""Synthetic tests for selection, spatial vetoes, movement and review."""

import base64
import json
import shutil

import companion
import compare_companion as trial
import margins
import numpy as np
import pytest
from inputs import FIT
from publish_shell import check_margin, rejected_sites
from scipy.sparse import diags

from trasluz.core.volume import Volume
from trasluz.mesh import TriangleMesh


def fixture():
    y, x = np.mgrid[:9, :9]
    points = np.column_stack((x.ravel(), y.ravel(), np.full(x.size, 3.1)))
    i = (9 * y + x)[:-1, :-1].ravel()
    tri = np.vstack([np.column_stack((i, i + 1, i + 10)), np.column_stack((i, i + 10, i + 9))])
    mesh = TriangleMesh(points, tri)
    raw = np.broadcast_to([0.12, 7.0, 0.85, 0.12, 0.04, 4.9, 0.98], (len(FIT), 81, 2, 7)).copy()
    extra = np.broadcast_to([0.5, 0.11, 0.05, 0.62, 0.55, 6.8, 1.0, 0.04], (len(FIT), 81, 8)).copy()
    fixed = np.arange(81) < 4
    dual = np.zeros(raw.shape[:2], bool)
    return (mesh, mesh), raw, dual, extra, "smooth", fixed


def test_localized_affine_consensus_preserves_direction_and_uncertainty():
    refs, raw, dual, extra, method, fixed = fixture()
    shift, unc, rival = companion.localize(raw, extra, companion.RULES[method])
    assert not rival.any()
    np.testing.assert_allclose(shift[0].shift, 0.113)
    np.testing.assert_allclose(unc, 0.05**2 + 0.21 * 0.01**2)
    edit = companion.edit(refs, raw, dual, extra, method, fixed)
    assert not edit.step[fixed].any()
    assert 0 < edit.step[:, 2].max() < 0.113
    margins.verify(refs, edit, edit.step)
    extra[:, :, 2] = 0.3
    assert not companion.edit(refs, raw, dual, extra, method, fixed).step.any()


@pytest.mark.parametrize("which", [1, 2, 5, 6, 7])
def test_drop_views_without_stable_profiles(which):
    refs, raw, dual, extra, method, fixed = fixture()
    extra[1:, :, which] = {1: 1.0, 2: 0.4, 5: -7.0, 6: 3.0, 7: 0.61}[which]
    assert not companion.edit(refs, raw, dual, extra, method, fixed).allowed.any()
    extra[0, :, 3] = 12.0
    with pytest.raises(ValueError, match="profile scale"):
        companion.edit(refs, raw, dual, extra, method, fixed)


def test_diffusion_rejects_islands_and_ablation_isolates_new_rule():
    graph = diags([1.0, 1.0], [-1, 1], shape=(19, 19)).tocsr()
    dual = np.zeros((3, 19), bool)
    dual[:, 7] = dual[:, 11] = True
    assert not margins.ambiguous(graph, dual)[9]
    assert companion.competing(graph, dual, np.zeros_like(dual))[9]
    refs, raw, dual, extra, method, fixed = fixture()
    extra[0, 40, 0] = 3.5
    assert not companion.edit(refs, raw, dual, extra, method, fixed).allowed[40]
    assert companion.edit(refs, raw, dual, extra, method, fixed, guard=False).allowed[40]
    dual[1, 40] = True
    assert not companion.edit(refs, raw, dual, extra, method, fixed, guard=False).allowed[40]


def test_only_project_direct_vetoes_to_their_measured_planes_and_check_tampering():
    refs, raw, dual, extra, method, fixed = fixture()
    extra[0, 40, 0] = 4.5
    dual[0, 43] = True
    edit = companion.edit(refs, raw, dual, extra, method, fixed)
    after = TriangleMesh(refs[0].points + edit.step, refs[0].triangles)
    fields = {
        "a__" + k: v
        for k, v in {
            "origin": refs[0].points,
            "profiles": raw,
            "dual": dual,
            "extra": extra,
            "protected": fixed,
            "votes": np.stack([(v.shift, v.weight) for v in edit.votes]),
            "allowed": edit.allowed,
            "support": edit.support,
            "lower": edit.lower,
            "upper": edit.upper,
            "adjacent": edit.adjacent,
            "shell": edit.step,
        }.items()
    }
    markers = []
    ok, layer = check_margin(refs[0], after, fields, "a", method, markers)
    assert np.array_equal(ok, edit.allowed)
    color = np.frombuffer(base64.b64decode(layer), dtype="u1")
    assert color[40] == 2 and color[43] == 2 and np.array_equal(ok, color == 3)
    group = {"slices": [{"number": 2, "after": ["visible"]}]}
    image = Volume(np.zeros((20, 26, 3)), np.diag([0.5, 1.0, 3.0, 1.0]))
    result = rejected_sites(group, image, 2.0, 0, markers)
    assert result == [{"part": 0, "slice": 2, "vertex": 40, "xy": [8.5, 4.5], "extra": True}]
    assert not rejected_sites(group, image, 2.0, 1, markers)
    with pytest.raises(ValueError, match="outside observed slab"):
        rejected_sites(group, image, 0.1, 0, markers)
    extra[0, 40, 0] = 0.0
    with pytest.raises(ValueError, match="Inconsistent"):
        check_margin(refs[0], after, fields, "a", method, [])


def test_validation_rule_freeze_and_control_motion(tmp_path):
    folder = trial.HERE / "companion-results"
    method = trial.verify(folder)
    assert set(trial.TEST).isdisjoint(trial.DEV)
    rows = trial.read(folder / "validation.csv")
    assert len(rows) == len(trial.TEST) * 31 * 4
    proof = json.loads((folder / "validation.json").read_bytes())
    assert trial.validate(rows[::-1], method) == {
        k: proof[k] for k in ("stats", "primary", "joint")
    }
    with pytest.raises(ValueError, match="Incomplete"):
        trial.validate(rows[:-1], method)
    row = next(r for r in rows if r["case"] == "bias_only" and r["method"] == method)
    row["peak"] = "0.01"
    with pytest.raises(ValueError, match="Motion"):
        trial.validate(rows, method)
    copy = tmp_path / "trial"
    shutil.copytree(folder, copy)
    with (copy / "development.csv").open("a") as stream:
        stream.write("\n")
    with pytest.raises(ValueError, match="Changed"):
        trial.verify(copy)


def test_replay_full_profile_challenge_and_report():
    import companion_report
    import companion_stress

    summary = companion_report.payload()
    assert summary["controls"] == 144 and summary["active"][-1] == 0
    for metric in summary["metrics"].values():
        assert np.shape(metric["values"]) == (4, 19, 12)
    assert summary["stress"] == companion_stress.run(summary["method"])
    assert summary["metrics"]["harm"]["reference"] == "repeat"
    assert summary["metrics"]["plane"]["worse"] == 1
    assert companion_report.render() == (companion_report.FOLDER / "estadisticas.html").read_text()
