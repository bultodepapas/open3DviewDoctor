"""The library's operations and the workspace, without Blender: numpy operations run anywhere."""

from __future__ import annotations

import numpy as np
import pytest

from trasluz.core.structures import StructureTable, Tier
from trasluz.core.volume import Volume
from trasluz.mesh import DisplayParameters, build_meshes
from trasluz.modeler import holdout, sandbox
from trasluz.modeler.verify import verify
from trasluz.modeler.workspace import Modelling, StepRefused, _printed
from trasluz.prepare import interpolate_labels


@pytest.fixture
def space(run, tmp_path):
    ids = {f"s{n}": k for n, k in enumerate(run.shown(), start=1)}
    return Modelling.create(tmp_path / "ws", run, ids, made_by="agent", opened_by="one")


BLOCK, LEFT, RIGHT, ROD, TUBE = "s1", "s2", "s3", "s4", "s5"


def step(name, **parameters):
    return [{"name": name, "parameters": parameters}]


#: Thin round structures lose more volume to a smooth surface than gate 5 allows, so it is put back.
REBUILD = step("rebuild") + step("restore_volume")


@pytest.mark.parametrize("structure", [BLOCK, LEFT, ROD, TUBE])
@pytest.mark.parametrize("steps", [REBUILD, step("fair"), REBUILD + step("fair")])
def test_library_steps_within_their_bounds_keep_the_tier(space, structure, steps):
    v, kept = space.apply(structure, steps)
    assert (v.decision, v.tier, kept) == ("measured", Tier.B, True), v.reasons
    assert not v.modelled_by_ai and v.numbers["change_max_mm"] > 0
    (part,) = verify(space.run, space.candidate()).parts
    assert (part.decision, part.numbers) == (v.decision, v.numbers)


def test_a_rebuilt_ball_comes_closer_to_the_true_ball_than_the_usual_fill(space):
    """The way the hold-out test prefers is also the one that is closer to the known shape.

    Against the fill with the usual reach. The run itself chose a longer reach for this ball and
    comes closer than the rebuilt one, which the test on its five slices does not show.
    """
    from trasluz.modeler.records import read_mesh

    def off(mesh):
        return np.abs(np.linalg.norm(mesh.points - [28, 0, 0], axis=1) - 11).mean()

    e = space.run.evidence("ball_left")
    usual = holdout.compare(e, lambda p: holdout.pipeline_surface(e, p, None, reach=0.5))
    ours, _ = space.hold_out(LEFT, REBUILD)
    assert ours.error_mm < usual.error_mm
    space.apply(LEFT, REBUILD)
    kept = space.state.parts[LEFT]["main"]
    mesh = read_mesh(space.folder / kept.file, kept.sha256)
    labels = space.run.labels
    filled = interpolate_labels(labels, target_spacing_mm=1.0, choose_reach=False).volume
    table = StructureTable(structures=[space.run.structure("ball_left")])
    known = labels.data * (labels.data == table.structures[0].label)
    only = filled.data * (filled.data == table.structures[0].label)
    before = build_meshes(
        Volume(known, labels.affine), table, DisplayParameters(), filled=Volume(only, filled.affine)
    )
    assert off(mesh) < off(before.meshes["ball_left"].display)


def test_the_pipeline_is_judged_with_the_reach_the_run_used(space):
    """Half of the ball's slices are too few to choose the reach again."""
    e = space.run.evidence("ball_left")
    assert space.run.reach("ball_left") == 0.75 and space.run.reach("block") == 0.5
    resolution = space.run.model_resolution_mm

    def score(reach):
        return holdout.compare(e, lambda p: holdout.pipeline_surface(e, p, resolution, reach=reach))

    _, pipeline = space.hold_out(LEFT, REBUILD)
    assert pipeline == score(0.75)
    assert pipeline.error_mm < score(None).error_mm == score(0.5).error_mm


def test_a_tube_is_an_estimate_with_its_distances_stated(space):
    v, kept = space.apply(ROD, step("tube"))
    assert v.decision == "modelled" and not kept  # an estimate is kept only when asked for
    v, kept = space.apply(ROD, step("tube"), keep_modelled=True)
    assert (v.tier, v.modelled_by_ai, kept) == (Tier.C, True, True) and "estimate" in v.reasons
    assert v.numbers["change_max_mm"] > 0 and v.numbers["added_max_mm"] > 1  # it crosses the gap
    assert v.numbers["added_beyond_gaps_px"] < 2


def test_a_bridge_joins_the_pieces_and_leaves_them_alone(space):
    v, kept = space.apply(ROD, step("bridge"), part="bridge1", keep_modelled=True)
    assert (v.decision, v.tier, kept) == ("modelled", Tier.C, True), v.reasons
    n = v.numbers
    assert n["gap_mm"] == pytest.approx(8)  # 6 mm, seen on slices 4 mm apart
    assert (n["gap_empty_slices"], n["joins"]) == (1, "1-2")
    data = space.run.labels.data == space.run.structure("rod").label
    assert n["smaller_piece_voxels"] == min(data[:, :, :10].sum(), data[:, :, 11:].sum()) > 0
    assert "main" not in space.state.parts[ROD]
    with pytest.raises(StepRefused) as error:
        space.apply(BLOCK, step("bridge"), part="bridge1")
    assert error.value.code == "operation_refused"


@pytest.mark.parametrize(
    ("structure", "steps"), [(ROD, step("bridge")), (TUBE, step("ghost", length_mm=12))]
)
def test_an_added_part_is_kept_only_when_asked_for(space, structure, steps):
    """The skill says so, and a model that believed it told a person the wrong thing."""
    v, kept = space.apply(structure, steps, part="extra")
    assert v.decision in ("modelled", "illustration") and not kept
    assert not space.state.parts and space.state.steps[-1].kept is False
    assert space.apply(structure, steps, part="extra", keep_modelled=True)[1]
    assert list(space.state.parts[structure]) == ["extra"]


def test_a_part_is_credited_with_the_test_of_the_way_it_was_filled(space):
    space.hold_out(LEFT, step("rebuild", reach=1.0))
    space.hold_out(LEFT, REBUILD)
    space.apply(LEFT, REBUILD + step("fair"))
    history = space.history_of(LEFT)
    assert [s.script for s in history] == ["rebuild", "restore_volume", "fair"]
    found = space.tested(LEFT, history)
    assert [s.script for s in found.steps] == ["rebuild", "restore_volume"]
    assert found.steps[0].parameters["reach"] == 0.5  # not the test with the other reach
    assert space.tested(LEFT, history[1:]) is None and space.tested(RIGHT, history) is None


def test_a_ghost_lies_outside_the_scan(space):
    v, _ = space.apply(TUBE, step("ghost", end="first", length_mm=12), part="ghost1")
    assert (v.decision, v.tier, v.modelled_by_ai) == ("illustration", Tier.D, True), v.reasons
    assert v.numbers["length_mm"] == pytest.approx(12, abs=1.5)
    assert v.numbers["inside_scan_mm"] <= 0.05
    with pytest.raises(StepRefused):
        space.apply(BLOCK, step("ghost"), part="ghost1")  # it does not reach the edge


def test_wrong_calls_are_refused_before_anything_runs(space):
    for call, code in [
        (lambda: space.apply("s9", step("fair")), "unknown_structure"),
        (lambda: space.apply(BLOCK, step("fair"), part="other"), "unknown_part"),
        (lambda: space.apply(ROD, step("bridge")), "needs_own_part"),
        (lambda: space.apply(ROD, step("fair") + step("bridge"), part="b"), "needs_own_part"),
        (lambda: space.hold_out(BLOCK, step("fair")), "start_with_rebuild"),
    ]:
        with pytest.raises(StepRefused) as error:
            call()
        assert error.value.code == code
    assert not space.state.steps


def test_undo_goes_back_to_the_measured_surface(space):
    space.apply(BLOCK, step("fair"))
    assert space.drop(BLOCK) and not space.drop(BLOCK)
    assert not verify(space.run, space.candidate()).parts
    assert [s.kind for s in space.state.steps] == ["operations", "undo"]


def test_a_workspace_survives_and_notices_another_model(space):
    space.apply(BLOCK, step("fair"))
    again = Modelling(space.folder, space.run)
    assert again.state == space.state
    again.state.model_sha256 = "0" * 64
    again.save()
    with pytest.raises(StepRefused) as error:
        Modelling(space.folder, space.run)
    assert error.value.code == "model_changed"


# -- scripts, where they cannot be contained -----------------------------------

SAVE = "import workshop\np = workshop.load('s1')\nprint('points', len(p.points) > 0)\n"


def test_a_script_is_refused_where_it_cannot_be_contained(space, monkeypatch):
    monkeypatch.setattr(sandbox, "contained", lambda: False)
    monkeypatch.delenv(sandbox.UNSAFE, raising=False)
    with pytest.raises(sandbox.NoSandbox):
        space.script(SAVE, [BLOCK])
    assert not space.state.steps


@pytest.fixture
def development(monkeypatch):
    """The flag for development with phantoms. The scripts of these tests are harmless."""
    monkeypatch.setattr(sandbox, "contained", lambda: False)
    monkeypatch.setenv(sandbox.UNSAFE, "1")


def test_a_script_goes_through_the_same_checks(space, development):
    good = SAVE + "workshop.save('s1', *workshop.run(p, 'fair'))"
    ((name, v, kept),), printed = space.script(good, [BLOCK])
    assert (name, v.decision, kept, printed) == (BLOCK, "measured", True, "points True")
    lie = SAVE + "workshop.save('s1', p.points + [3, 0, 0], p.triangles)"
    ((_, v, kept),), _ = space.script(lie, [BLOCK])
    assert v.decision == "rejected" and not kept
    assert (space.folder / "steps/002/script.py").read_text() == lie


def test_a_script_cannot_relabel_what_it_made(space, development):
    """A role is a claim. An honest claim lowers the part, a false one is caught by the numbers."""
    code = SAVE + "workshop.save('s1', *workshop.run(p, 'fair'), role='estimate')"
    ((_, v, kept),), _ = space.script(code, [BLOCK])
    assert v.decision == "modelled" and v.tier is Tier.C and not kept
    for part, role in (("main", "bridge"), ("extra", "surface")):
        code = SAVE + f"workshop.save('s1', p.points, p.triangles, part='{part}', role='{role}')"
        with pytest.raises(StepRefused) as error:
            space.script(code, [BLOCK])
        assert error.value.code == "needs_own_part"


def test_a_script_that_fails_says_where(space, development):
    for code, wanted, detail in [
        (SAVE + "x = 1 / 0", "script_error", "ZeroDivisionError in line 4"),
        (SAVE, "nothing_saved", ""),
        ("import workshop\nworkshop.load('s2')", "script_error", ""),  # it was not given s2
    ]:
        with pytest.raises(StepRefused) as error:
            space.script(code, [BLOCK])
        assert error.value.code == wanted and detail in error.value.detail


@pytest.mark.parametrize(
    "code",
    [
        "import os", "from subprocess import run", "import socket", "import urllib.request",
        "eval('1')", "open('/etc/passwd')", "().__class__", "__import__('os')", "from . import x",
        "def broken(:", "x = 1\n" * 10_000,
    ],
)  # fmt: skip
def test_the_first_look_at_a_script(code):
    with pytest.raises(sandbox.ScriptRefused):
        sandbox.screen(code)


def test_the_operator_is_told_why_there_is_no_sandbox(monkeypatch):
    assert sandbox.JAIL.is_file() and sandbox.JAIL.suffix == ".txt", "package data holds no .sh"
    monkeypatch.setattr(sandbox, "blender", lambda: None)
    sandbox.obstacle.cache_clear()
    assert sandbox.obstacle() and not sandbox.contained()
    sandbox.obstacle.cache_clear()


def test_the_first_look_lets_a_modelling_script_pass():
    sandbox.screen("import numpy as np, bpy, bmesh, workshop\nfrom math import pi\n")


def test_what_blender_says_itself_is_not_passed_on():
    said = "Blender 5.2\n00:00.070  system.path      | WARNING Could not list\n1:02 is mine\n"
    assert _printed(said) == "1:02 is mine"


# -- beside the verdict ------------------------------------------------------------------


def test_a_step_says_what_the_part_was_before_it(space):
    space.apply(BLOCK, step("rebuild"))
    first = space.state.parts[BLOCK]["main"].verdict.numbers
    beside = space.beside[BLOCK, "main"]
    assert beside.before == space.run.numbers("block") and beside.before["change_max_mm"] == 0
    space.apply(BLOCK, step("fair"))
    assert space.beside[BLOCK, "main"].before == first
    assert [s.script for s in space.beside[BLOCK, "main"].history] == ["rebuild", "fair"]


def test_the_distance_to_the_images_edges_follows_the_surface(space):
    """The phantom's edges are where its solids end, so a surface moved by 1 mm is that far off."""
    from modeler_helpers import grown

    from trasluz.modeler.measures import edge_distance_mm

    run = space.run
    own = run.measured("block")
    near, off = (
        edge_distance_mm(m, run.image(), run.slice_axis) for m in (own, grown(own, 1.0))
    )
    assert near < 0.5 and off == pytest.approx(1.0, abs=0.3)
    space.apply(BLOCK, step("fair"))
    before, after = space.beside[BLOCK, "main"].edge_mm
    assert before == near and after > 0


def test_a_dry_run_says_what_would_happen_and_changes_nothing(space, development):
    good = SAVE + "workshop.save('s1', *workshop.run(p, 'fair'))"

    def files():
        return {p: p.read_bytes() for p in space.folder.rglob("*") if p.is_file()}

    was, state = files(), space.state.model_dump(exclude={"dry_runs"})
    ((_, v, kept),), printed = space.script(good, [BLOCK], dry=True)
    assert (v.decision, kept, printed) == ("measured", True, "points True")
    with pytest.raises(StepRefused):
        space.script(SAVE, [BLOCK], dry=True)
    now = files()
    assert {p for p in now if now[p] != was.get(p)} == {space.folder / "workspace.json"}
    assert space.state.model_dump(exclude={"dry_runs"}) == state
    assert Modelling(space.folder, space.run).state.dry_runs == 2
    ((_, real, kept),), _ = space.script(good, [BLOCK])
    assert kept and real == v and space.state.dry_runs == 2


def test_what_a_script_printed_comes_back_when_it_fails(space, development):
    for code in (SAVE, SAVE + "x = 1 / 0", SAVE + "raise workshop.Refused('no')"):
        with pytest.raises(StepRefused):
            space.script(code, [BLOCK])
        assert space.printed == "points True"
    long = "for n in range(3000):\n    print('line', n)\n"
    with pytest.raises(StepRefused):
        space.script(long, [BLOCK])
    first, *rest = space.printed.split("\n")
    assert first.startswith("(cut:") and rest[-1] == "line 2999"
    assert len(space.printed) <= 2100
    space.hold_out(BLOCK, code=SAVE + "workshop.save('s1', *workshop.run(p, 'rebuild'))")
    assert space.printed == "points False\npoints False"  # the two halves of the test
