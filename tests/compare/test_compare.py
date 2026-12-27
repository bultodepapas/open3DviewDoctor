"""Two runs side by side. What must come out follows from the definition of the phantoms."""

from __future__ import annotations

import json
import re
import shutil
from dataclasses import replace

import numpy as np
import pytest

from trasluz import cli
from trasluz.compare import Comparison, NotComparable, as_table, compare_runs
from trasluz.core.hashing import HashMismatch, sha256_file, write_sidecar
from trasluz.core.structures import State
from trasluz.mesh import TriangleMesh
from trasluz.modeler.merge import merge
from trasluz.modeler.records import CandidateManifest, CandidatePart, Step, write_mesh
from trasluz.modeler.rundir import RunFolder
from trasluz.phantoms import Sphere, make_grid
from trasluz.phantoms.generate import Item, render
from trasluz.run import run_study

BALL, SMALL, GAP = 12.0, 6.0, 30.0
SHAPE, SPACING = (90, 45, 45), (1.0, 1.0, 1.0)


def scene(radius=BALL, *, second=True, spacing=SPACING, shape=SHAPE):
    items = [Item("ball", Sphere((-15, 0, 0), radius), 100.0)]
    if second:
        items.append(Item("small", Sphere((GAP - 15, 0, 0), SMALL), 200.0))
    return render("balls", items, shape, make_grid(shape, spacing))


def make_run(folder, name, labels, *, image=None, **more):
    """A run on the image of one phantom with the labels of another, as another model would give."""
    at = folder / f"{name}-in"
    labels.save(at)
    (image or scene()).save(folder / f"{name}-image")
    result = run_study(
        folder / f"{name}-image/image.nii.gz", folder / name,
        labels_path=at / "labels.nii.gz", table_path=at / "structures.json", **more,
    )  # fmt: skip
    return result.out_dir


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    """Finished runs that the tests only read."""
    folder = tmp_path_factory.mktemp("compare")
    return {
        "usual": make_run(folder, "usual", scene()),
        "again": make_run(folder, "again", scene()),
        "larger": make_run(folder, "larger", scene(BALL + 2)),
        "alone": make_run(folder, "alone", scene(second=False)),
        "one_reader": make_run(folder, "one_reader", scene(), second_reader=False),
        "other_study": make_run(folder, "other_study", scene(), image=scene(BALL + 1)),
    }


def _copy(run, to):
    return shutil.copytree(run, to)


def fields(comparison):
    return {d.field: (d.a, d.b) for d in comparison.how_made.differences}


# -- the same, and not the same ---------------------------------------------------------


@pytest.mark.parametrize("other", ["usual", "again"])
def test_a_run_and_its_repetition_do_not_differ(runs, other):
    c = compare_runs(runs["usual"], runs[other])
    assert c.same_images and c.same_label_map and c.how_made.same_recipe
    assert c.how_made.differences == [] and c.study_checks == [] and c.agents is None
    for s in c.structures:
        assert s.surfaces.identical and s.surfaces.larger.max_mm == 0.0
        assert s.volume_difference_mm3 == 0.0 and s.checks == []
    assert "No difference in 2 structures." in as_table(c)


def test_another_setting_is_the_one_difference(runs):
    c = compare_runs(runs["usual"], runs["one_reader"])
    assert fields(c) == {"ingest.second_reader": (True, False)}
    assert c.how_made.same_recipe is False
    assert all(s.surfaces.identical for s in c.structures)


def test_a_ball_with_a_larger_radius_differs_by_that_radius(runs):
    c = compare_runs(runs["usual"], runs["larger"])
    assert c.same_images and not c.same_label_map
    assert set(fields(c)) == {"segment.labels_sha256"}
    ball = c.structure("ball")
    for way in (ball.surfaces.a_to_b, ball.surfaces.b_to_a):
        assert way.mean_mm == pytest.approx(2.0, abs=0.15)
        assert 2.0 < way.p95_mm <= way.max_mm < 3.0  # within a voxel
    true = 100 * (((BALL + 2) / BALL) ** 3 - 1)
    assert ball.volume_difference_pct == pytest.approx(true, abs=2.0)
    assert ball.volume_difference_mm3 == ball.b.volume_mm3 - ball.a.volume_mm3 > 0
    assert ball.a.round_trip.deviation_p95_mm < 1 and ball.b.round_trip.deviation_p95_mm < 1
    assert c.structure("small").surfaces.larger.max_mm < 1e-6
    back = compare_runs(runs["larger"], runs["usual"]).structure("ball")
    assert back.surfaces.a_to_b == ball.surfaces.b_to_a and back.volume_difference_mm3 < 0


def test_a_structure_that_only_one_run_has(runs):
    c = compare_runs(runs["usual"], runs["alone"])
    small = c.structure("small")
    assert (small.present_in, small.b, small.surfaces) == ("a", None, None)
    assert small.a.state is State.CONSISTENT and small.volume_difference_mm3 is None
    assert compare_runs(runs["alone"], runs["usual"]).structure("small").present_in == "b"
    assert "Only in A: small" in as_table(c)


def test_a_piece_that_only_one_run_has_shows_in_one_direction(tmp_path):
    """The label ``ball`` holds the second ball too, whose far side is 30 mm from the first one's."""
    one = scene(SMALL, second=False)
    two = scene(SMALL)
    both = two.labels.with_data((two.labels.data > 0).astype(np.uint16))
    a = make_run(tmp_path, "a", one)
    b = make_run(tmp_path, "b", replace(one, labels=both))
    ball = compare_runs(a, b).structure("ball")
    assert ball.surfaces.a_to_b.max_mm < 0.01
    assert ball.surfaces.b_to_a.max_mm == pytest.approx(GAP, abs=1.0)


def test_another_fill_between_thick_slices(tmp_path, monkeypatch):
    thick = {"spacing": (1.0, 1.0, 5.0), "shape": (90, 45, 13)}
    a = make_run(tmp_path, "a", scene(**thick), image=scene(**thick))
    monkeypatch.setattr("trasluz.run.FILL_TO_MM", 10.0)
    monkeypatch.setattr("trasluz.run.TIER_A_MAX_VOXEL_MM", 6.0)
    b = make_run(tmp_path, "b", scene(**thick), image=scene(**thick))
    c = compare_runs(a, b)
    found = fields(c)
    assert found["prepare.filled"] == (True, False)
    assert found["prepare.fill_above_mm"] == (1.25, 6.0)
    # One entry per setting: what was noted for single structures says nothing without the stage.
    only_a = [d for d in c.how_made.differences if d.present_in == "a"]
    assert {"prepare.fill_to_mm", "prepare.method"} <= {d.field for d in only_a}
    assert not [name for name in found if ".ball." in name]
    ball = c.structure("ball")
    assert 0 < ball.surfaces.larger.mean_mm < 2.5  # half a slice interval
    assert ball.volume_difference_mm3 == 0.0  # volumes come from the scan's own grid


# -- what cannot be compared ------------------------------------------------------------


def test_runs_of_different_images_are_refused_unless_asked_for(runs):
    with pytest.raises(NotComparable, match="files of the series differ"):
        compare_runs(runs["usual"], runs["other_study"])
    c = compare_runs(runs["usual"], runs["other_study"], other_study=True)
    assert not c.same_images and c.images_differ
    assert "NOT the same images" in as_table(c)
    assert {"images.series_sha256", "images.volume_sha256"} <= set(fields(c))


def test_the_same_files_on_another_grid_are_not_the_same_images(runs, tmp_path):
    other = _copy(runs["usual"], tmp_path / "x")

    def another_stack(making):
        making["images"]["volume_sha256"] = "0" * 64
        making["images"]["affine_lps"][0][3] += 1.0

    _edit(other, another_stack)
    with pytest.raises(NotComparable, match="two different stacks"):
        compare_runs(runs["usual"], other)


def test_a_refused_run_has_nothing_to_compare(runs, tmp_path):
    (tmp_path / "empty").mkdir()
    run_study(tmp_path / "empty", tmp_path / "out")
    with pytest.raises(NotComparable, match="Run B ended as 'refused'"):
        compare_runs(runs["usual"], tmp_path / "out")
    with pytest.raises(NotComparable, match="Run A is not in its folder"):
        compare_runs(tmp_path / "empty", runs["usual"])


def test_a_run_that_a_gate_stopped_has_no_surfaces(runs, tmp_path):
    other = _copy(runs["usual"], tmp_path / "x")
    (other / "mesh/meshes.json").unlink()
    c = compare_runs(runs["usual"], other)
    assert all(s.surfaces is None and s.volume_difference_mm3 == 0 for s in c.structures)
    assert as_table(c)


def test_a_surface_that_changed_on_disk_is_not_measured(runs, tmp_path):
    other = _copy(runs["larger"], tmp_path / "x")
    path = other / "mesh/display/ball.vtp"
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(HashMismatch):
        compare_runs(runs["usual"], other)


# -- runs from before the record -----------------------------------------------------------


def _edit(run, change):
    path = run / "run.json"
    said = json.loads(path.read_text())
    if change is None:
        del said["making"]
    else:
        change(said["making"])
    path.write_text(json.dumps(said))
    write_sidecar(path)


def test_an_old_run_is_compared_by_what_its_report_says(runs, tmp_path):
    old = _copy(runs["larger"], tmp_path / "old")
    _edit(old, None)
    c = compare_runs(runs["usual"], old)
    assert c.same_images and c.how_made.taken_from == "report" and c.how_made.same_recipe is None
    assert c.a.run_id and c.b.run_id is None and c.b.machine is None
    assert c.structure("ball").surfaces.larger.mean_mm == pytest.approx(2.0, abs=0.15)
    assert c.b.seconds  # times were always recorded, the machine was not
    text = as_table(c)
    assert "not recorded for both" in text and "a machine that was not recorded" in text
    stranger = _copy(runs["other_study"], tmp_path / "stranger")
    _edit(stranger, None)
    with pytest.raises(NotComparable, match="files of the series differ"):
        compare_runs(old, stranger)


# -- versions that an agent worked on -------------------------------------------------------


def _agent(run, tmp_path, parts, made_by):
    """Hand in surfaces the way the modelling workspace does."""
    folder = tmp_path / f"candidate-{made_by}"
    (folder / "meshes").mkdir(parents=True)
    entries = []
    for key, mesh in parts.items():
        file = f"meshes/{key}.npz"
        step = Step(script="script", sha256="0" * 64)
        entries.append(
            CandidatePart(key=key, file=file, sha256=write_mesh(mesh, folder / file), history=[step])
        )
    source = RunFolder(run)
    CandidateManifest(made_by=made_by, model_sha256=source.model_sha256, parts=entries).save(folder)
    merge(source, folder, run / "agent")


def _grown(run, key, centre, by):
    mesh = RunFolder(run).measured(key)
    out = mesh.points - centre
    out /= np.linalg.norm(out, axis=1, keepdims=True)
    return TriangleMesh(mesh.points + by * out, mesh.triangles)


@pytest.fixture(scope="module")
def with_agents(runs, tmp_path_factory):
    folder = tmp_path_factory.mktemp("agents")
    a, b = (_copy(runs["usual"], folder / name) for name in "ab")
    ball, small = np.array([-15.0, 0, 0]), np.array([GAP - 15, 0, 0])
    _agent(a, folder, {"ball": _grown(a, "ball", ball, 0.05)}, "one")
    moved = _grown(b, "small", small, 0.0)
    moved = TriangleMesh(moved.points + [0, 9, 0], moved.triangles)
    _agent(b, folder, {"ball": _grown(b, "ball", ball, 0.4), "small": moved}, "two")
    return a, b


def test_what_each_agents_parts_count_as_and_how_far_they_went(with_agents):
    c = compare_runs(*with_agents)
    assert all(s.surfaces.identical for s in c.structures)  # the measured models are the same
    a, b = c.agents.a, c.agents.b
    assert (a.made_by, b.made_by) == ("one", "two") and a.of_this_model and b.of_this_model
    decided = {(d.key, d.part): (d.a, d.b) for d in c.agents.decisions}
    assert decided == {("ball", "main"): ("measured", "modelled"), ("small", "main"): (None, "rejected")}
    assert a.parts[0].from_measured.larger.mean_mm == pytest.approx(0.05, abs=0.01)
    by_key = {p.key: p for p in b.parts}
    assert by_key["ball"].from_measured.larger.mean_mm == pytest.approx(0.4, abs=0.02)
    assert by_key["small"].from_measured is None and by_key["small"].steps == 1
    assert set(c.agents.between) == {"ball"}
    assert c.agents.between["ball"].larger.mean_mm == pytest.approx(0.35, abs=0.02)
    assert "Versions that an AI agent worked on" in as_table(c)


def test_only_one_run_has_an_agents_version(with_agents, runs):
    c = compare_runs(runs["usual"], with_agents[0])
    assert c.agents.a is None and c.agents.b.made_by == "one" and c.agents.between == {}
    assert "A: no such version" in as_table(c)


def test_an_agents_version_of_another_model_states_no_distance(with_agents, tmp_path):
    stale = _copy(with_agents[0], tmp_path / "stale")
    model = stale / "model.glb"
    model.write_bytes(model.read_bytes() + b"\0")
    side = compare_runs(with_agents[1], stale).agents.b
    assert side.of_this_model is False and side.parts[0].from_measured is None


# -- the outputs ----------------------------------------------------------------------------


def test_no_run_is_called_better(runs, with_agents, tmp_path):
    judging = re.compile(r"better|worse|accura|closer|improv|correct|wrong", re.IGNORECASE)
    for pair in ((runs["usual"], runs["larger"]), with_agents):
        c = compare_runs(*pair)
        assert not judging.search(as_table(c)) and not judging.search(c.model_dump_json())
        assert str(tmp_path.parent) not in c.model_dump_json()


def test_the_command(runs, tmp_path, capsys):
    out = tmp_path / "c.json"
    before = {p: sha256_file(p) for p in runs["usual"].rglob("*") if p.is_file()}
    assert cli.main(["compare", str(runs["usual"]), str(runs["larger"]), "--out", str(out)]) == 0
    assert "differs by" in capsys.readouterr().out
    assert Comparison.load(out).structure("ball").present_in == "both"
    assert before == {p: sha256_file(p) for p in runs["usual"].rglob("*") if p.is_file()}
    assert cli.main(["compare", str(runs["usual"]), str(runs["other_study"])]) == 3
    assert "refused:" in capsys.readouterr().err
