"""Inferred parts: three blocks in a row, each with two wings and a spur. In the labels the middle one
has no right wing; the image shows it."""

from __future__ import annotations

import json
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from modeler_helpers import moved, with_ball

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from tools_helpers import OPEN, build, make_workspace, ok

from trasluz.core.structures import State, Tier
from trasluz.export import read_glb
from trasluz.mesh import TriangleMesh, mesh_stats
from trasluz.modeler import inferred, references, rules
from trasluz.modeler.merge import AGENT_GLB, AGENT_RECORD, ILLUSTRATIONS_GLB, AgentModel, merge
from trasluz.modeler.records import Basis, read_mesh
from trasluz.modeler.rundir import RunFolder
from trasluz.modeler.verify import judge_mesh, verify
from trasluz.modeler.workspace import Modelling, StepRefused
from trasluz.phantoms.generate import Item, render
from trasluz.phantoms.grids import make_grid
from trasluz.phantoms.shapes import Box, BoxUnion
from trasluz.run import run_study
from trasluz.tools import Registry
from trasluz.tools.admin import add_phantom

KEYS = {"s1": "vertebrae_L2", "s2": "vertebrae_L3", "s3": "vertebrae_L4", "s4": "other_left"}
#: Middle and size of the missing wing of the middle block, in LPS mm. Patient right is -x.
WING = (-21.0, 6.0, 0.0), (14.0, 9.0, 12.0)


def row(missing):
    items = []
    for name, z in (("vertebrae_L2", 28), ("vertebrae_L3", 0), ("vertebrae_L4", -28)):
        body, wings = Box((0, 0, z), (28, 24, 20)), [Box((21, 6, z), (14, 9, 12)), Box((0, 20, z), (8, 20, 12))]
        if not (missing and z == 0):
            wings.append(Box((-21, 6, z), (14, 9, 12)))
        items.append(Item(name, BoxUnion((body, *wings)), 100.0))
    items.append(Item("other_left", Box((44, -20, 0), (8, 8, 40)), 100.0, side="left"))
    return render("row", items, (110, 70, 23), make_grid((110, 70, 23), (1.0, 1.0, 4.0)))


@pytest.fixture(autouse=True)
def no_reference_shape(monkeypatch):
    """The phantom's blocks are nobody's vertebrae, also where a reference shape is installed."""
    monkeypatch.delenv(references.FOLDER, raising=False)


@pytest.fixture(scope="module")
def row_run(tmp_path_factory):
    folder = tmp_path_factory.mktemp("inferred")
    row(False).save(folder / "whole")
    row(True).save(folder / "less")
    done = run_study(
        folder / "whole/image.nii.gz", folder / "run",
        labels_path=folder / "less/labels.nii.gz", table_path=folder / "less/structures.json",
    )  # fmt: skip
    assert done.status == "complete"
    return RunFolder(folder / "run")


@pytest.fixture
def work(row_run, tmp_path):
    return Modelling.create(tmp_path / "ws", row_run, KEYS, made_by="test", opened_by="a")


def step(name, **parameters):
    return [{"name": name, "parameters": parameters}]


def box(middle, size):
    """A closed box as a mesh."""
    m, h = np.array(middle, float), np.array(size, float) / 2
    p = np.array([[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]) * h + m
    quads = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    t = [(a, b, c) for q in quads for a, b, c in ((q[0], q[1], q[2]), (q[0], q[2], q[3]))]
    return TriangleMesh(p, np.array(t))


AGREED = Basis(kind="drawn", agrees={"symmetry": 90.0, "above": 90.0, "below": 90.0})
#: As much of the wing as a part without a reference may add.
SMALL = box((-17.5, 6.0, 0.0), (8.0, 8.0, 11.0))


@pytest.mark.parametrize(
    ("given", "kind", "source"),
    [
        (step("infer_symmetry"), "symmetry", None),
        (step("infer_neighbour", neighbour="above"), "neighbour", "vertebrae_L2"),
        (step("infer_neighbour", neighbour="below"), "neighbour", "vertebrae_L4"),
    ],
)
def test_a_missing_wing_comes_back_as_inferred(work, given, kind, source):
    verdict, kept = work.apply("s2", given, part="wing", keep_modelled=True)
    assert (verdict.decision, verdict.reasons, kept) == ("inferred", [kind], True)
    assert (verdict.tier, verdict.state, verdict.modelled_by_ai) == (Tier.D, State.CARE, True)
    assert (verdict.basis.kind, verdict.basis.from_structure) == (kind, source)
    assert len(verdict.basis.agrees) == 3 and min(verdict.basis.agrees.values()) > 60
    item = work.state.parts["s2"]["wing"]
    mesh = read_mesh(work.folder / item.file, item.sha256)
    low, high = np.array(WING[0]) - np.array(WING[1]) / 2, np.array(WING[0]) + np.array(WING[1]) / 2
    # Slices 4 mm apart show 12 mm as three or four of them, and where the part meets the body it
    # may run along it by some 3 mm.
    assert (mesh.points > low - [1.5, 3.0, 3.5]).all()
    assert (mesh.points < high + [2.5, 3.0, 3.5]).all()
    assert mesh_stats(mesh).signed_volume_mm3 == pytest.approx(np.prod(WING[1]), rel=0.3)
    assert "main" not in work.state.parts["s2"]


def test_it_is_kept_only_if_somebody_asked(work):
    verdict, kept = work.apply("s2", step("infer_symmetry"), part="wing")
    assert verdict.decision == "inferred" and not kept and not work.state.parts.get("s2")


def test_what_cannot_be_asked_is_refused(work):
    for name, given in (
        ("s1", step("infer_neighbour", neighbour="above")),  # the first of the row
        ("s4", step("infer_symmetry")),  # the left one of a pair
        ("s2", step("infer_reference")),  # no reference shape here
        ("s1", step("infer_symmetry")),  # nothing is missing
    ):
        with pytest.raises(StepRefused) as error:
            work.apply(name, given, part="wing")
        assert error.value.code == "operation_refused"
    with pytest.raises(StepRefused) as error:
        work.apply("s2", step("infer_symmetry"))  # never the structure itself
    assert error.value.code == "needs_own_part"


def test_an_inferred_part_never_becomes_the_structure(work):
    work.apply("s2", step("infer_symmetry"), part="wing", keep_modelled=True)
    with pytest.raises(StepRefused):
        work.apply("s2", step("rebuild"), part="wing")


def test_neighbours_are_of_the_same_kind_and_shown():
    shown = ["vertebrae_T12", "vertebrae_L1", "vertebrae_L2", "vertebrae_L5", "sacrum"]
    assert references.neighbours("vertebrae_L1", shown) == {"below": "vertebrae_L2"}
    assert references.neighbours("vertebrae_L5", shown) == {}
    assert references.neighbours("sacrum", shown) == {}


def judged(run, mesh, basis=AGREED, **more):
    return judge_mesh(run, "vertebrae_L3", "x", "inferred", mesh, basis=basis, **more)


def test_a_small_drawn_part_in_the_right_place_is_shown(row_run):
    v = judged(row_run, SMALL)
    assert (v.decision, v.reasons, v.cautions) == ("inferred", ["drawn"], [])
    assert v.numbers["unlike"] < 0.3


@pytest.mark.parametrize(
    ("mesh", "reason"),
    [
        (moved(SMALL, (-12, 0, 0)), "not_attached"),
        (moved(SMALL, (8, 0, 0)), "enters_the_measured_surface"),
        (moved(SMALL, (2, -24, 0)), "looks_like_surroundings"),
        (box((0, 6, 12), (8, 8, 18)), "enters_another_structure"),
        (box((-20, 6, 0), (13, 18, 19)), "too_large_for_its_basis"),
        (box((-24, 6, 0), (24, 4, 8)), "too_far_for_its_basis"),
        (box((-45, 6, 0), (62, 2, 2)), "outside_the_images"),
        (with_ball(SMALL, (-20, 6, 0), 2.0), "crosses_itself"),
        (with_ball(SMALL, (-30, 6, 0), 2.0), "several_bodies"),
        (TriangleMesh(SMALL.points, SMALL.triangles[1:]), "not_closed"),
    ],
)
def test_a_wrong_part_is_refused_and_says_why(row_run, mesh, reason):
    v = judged(row_run, mesh)
    assert v.decision == "rejected" and reason in v.reasons
    assert v.tier is None


def test_other_bases_must_agree(row_run):
    alone = Basis(kind="drawn", agrees={"symmetry": 10.0, "above": 5.0, "below": 0.0})
    assert "other_bases_disagree" in judged(row_run, SMALL, alone).reasons


def test_what_is_not_known_is_said(row_run):
    v = judged(row_run, SMALL, Basis(kind="drawn"))
    assert v.decision == "inferred" and v.cautions == ["no_other_basis"]
    v = judged(row_run, SMALL, images=False)
    assert v.decision == "inferred" and v.cautions == ["images_silent"]
    v = judged(row_run, SMALL, Basis(kind="drawn"), images=False)
    assert v.decision == "rejected" and "nothing_supports_it" in v.reasons


def test_two_inferred_parts_do_not_share_a_place(row_run):
    v = judged(row_run, SMALL, same=[SMALL])
    assert v.decision == "rejected" and "inferred_already" in v.reasons
    assert "inferred_already" in judged(row_run, SMALL, others=[SMALL]).reasons


def test_a_second_series_can_object_and_never_promotes(row_run, monkeypatch):
    whole, less = row(False), row(True)
    matrix = np.eye(4)

    def asked(image, labels):
        other = inferred.Other(image, labels, matrix)
        monkeypatch.setattr(inferred, "other_series", lambda run: [other])
        return judged(row_run, SMALL)

    v = asked(whole.image, whole.labels)  # outlined there
    assert (v.decision, v.tier) == ("inferred", Tier.D)
    assert v.reasons == ["drawn", "outlined_in_another_series"]
    v = asked(less.image, less.labels)  # the place is empty there
    assert v.decision == "rejected" and "another_series_speaks_against" in v.reasons


def test_a_script_that_infers_has_drawn(work, monkeypatch):
    monkeypatch.setenv("TRASLUZ_UNSAFE_SCRIPTS", "1")
    code = (
        "import workshop\n"
        "piece = workshop.load('s2')\n"
        "points, triangles = workshop.run(piece, 'infer_symmetry', reach_mm=6.0)\n"
        "assert piece.room.left(points).min() > -0.5\n"
        "workshop.save('s2', points, triangles, part='wing', role='inferred')\n"
    )
    # A script gets neither the pair's flag nor the neighbours; the mirror needs only the surface.
    made, _ = work.script(code, ["s2"], keep_modelled=True)
    _, verdict, _ = made[0]
    assert verdict.basis.kind == "drawn" and verdict.numbers["basis"] == "drawn"


@pytest.fixture
def handed_in(work, tmp_path, row_run):
    work.apply("s2", step("infer_symmetry"), part="wing", keep_modelled=True)
    return merge(row_run, work.candidate(), tmp_path / "agent"), tmp_path / "agent"


def test_an_inferred_part_is_marked_and_apart(handed_in, row_run):
    record, folder = handed_in
    assert set(read_glb(folder / AGENT_GLB)[0]) == set(row_run.shown())  # never in the model itself
    nodes, _ = read_glb(folder / ILLUSTRATIONS_GLB)
    assert list(nodes) == ["vertebrae_L3__wing"]
    said = nodes["vertebrae_L3__wing"].extras
    assert said["part_of"] == "vertebrae_L3"
    assert (said["decision"], said["basis"], said["tier"]) == ("inferred", "symmetry", "D")
    assert said["modelled_by_ai"] is True and said["state"] == "check_with_care"
    assert said["text_en"].startswith("Inferred by the AI from the other side")
    assert record.counts["inferred"] == 1 and record.counts["illustration"] == 0
    part = next(s for s in record.structures if s.key == "vertebrae_L3")
    assert part.shown == "measured" and part.parts[0].file == ILLUSTRATIONS_GLB
    assert part.parts[0].basis.kind == "symmetry" and part.parts[0].text["en"] == said["text_en"]


def test_a_record_from_before_still_loads(handed_in):
    _, folder = handed_in
    text = json.loads((folder / AGENT_RECORD).read_text())
    text["schema_version"] = "0.4"
    del text["counts"]["inferred"]
    for s in text["structures"]:
        for p in s["parts"]:
            del p["basis"]
            p["decision"], p["role"] = "illustration", "ghost"
    old = AgentModel.model_validate(text)
    assert [p.basis for s in old.structures for p in s.parts] == [None]


def test_the_files_are_judged_again(work, row_run):
    work.apply("s2", step("infer_symmetry"), part="wing", keep_modelled=True)
    assert verify(row_run, work.candidate()).part("vertebrae_L3", "wing").decision == "inferred"


def test_the_library_and_the_checks_have_the_same_limits():
    from modeler import operations as library

    for op in library.CATALOGUE.values():
        if op["makes"] == "inferred":
            limit = rules.INFERRED_BY[op["basis"]]
            assert op["parameters"]["reach_mm"]["high"] == limit["reach_mm"]
            allowed = library.UNLIKE_MM.get(op["basis"], library.MISFIT_MM)
            assert allowed == limit["residual_mm"]


# -- through the tools, with the two agents ---------------------------------------


@pytest.fixture(scope="module")
def place(tmp_path_factory):
    root = tmp_path_factory.mktemp("inferred-tools")
    shown = replace(row(True), image=row(False).image)
    trusted = OPEN.model_copy(update={"preapproved": (*OPEN.preapproved, "model_submit")})
    workspace = make_workspace(root, [add_phantom(root, "a", shown)], trusted)
    build(Registry(workspace, caller="set-up"))
    return workspace


def test_both_agents_see_what_it_rests_on_and_the_auditor_can_only_take_away(place):
    modeller = Registry(place, session=place.session("m"), caller="modeller")
    auditor = Registry(place, session=place.session("a"), caller="auditor")

    def report_of(agent):  # every session has ids of its own
        return ok(agent.call("list_studies"))["studies"][0]["latest"]["report_id"]

    opened = ok(modeller.call("model_open", {"report_id": report_of(modeller)}))
    space, ids = opened["workspace_id"], [s["structure_id"] for s in opened["structures"]]
    given = {"workspace_id": space, "structure_ids": ids, "part": "wing",
             "operations": [{"name": "infer_symmetry"}]}  # fmt: skip
    out = ok(modeller.call("model_apply", given))  # only one of them lacks a wing
    (made,) = out["results"]
    assert made["kept"]["code"] == "not_kept_estimate" and len(out["refused"]) == len(ids) - 1
    here = made["structure_id"]
    out = ok(modeller.call("model_apply", {**given, "structure_ids": [here], "keep_modelled": True}))
    (made,) = out["results"]
    assert made["kind"] == made["decision"]["code"] == "inferred"
    assert made["decision"]["text"]["en"].startswith("Inferred by the AI from the other side")
    assert made["basis"]["kind"] == "symmetry" and set(made["basis"]["agrees_pct"]) >= {"above", "below"}
    handed = ok(modeller.call("model_submit", {"workspace_id": space}))
    assert handed["counts"]["inferred"] == 1 and handed["counts"]["measured"] == 0

    got = ok(auditor.call("audit_get", {"report_id": report_of(auditor)}))
    (part,) = got["parts"]
    assert part["basis"] == made["basis"] and part["kept_on_request"] is True
    assert part["gains"] == [] and "too_much_modelled" not in part["signs"]
    assert {"unlike", "residual_mm", "first_disagrees_pct"} <= {r["number"] for r in part["readings"]}

    def decide(decision, *reasons):
        item = {"structure_id": here, "part": "wing", "decision": decision, "reasons": list(reasons)}
        said = {"workspace_id": got["workspace_id"], "decisions": [item]}
        return ok(auditor.call("audit_decide", said))["counts"]

    assert decide("care", "images_say_little")["inferred"] == 1
    counts = decide("reject", "drawn_without_reference")
    assert counts["inferred"] == 0 and counts["rejected"] == 1


def test_the_mirror_goes_on_past_the_edge_of_the_scan(tmp_path):
    """The block's right wing ends at x = -28, and the scan at -20. Its left wing is whole."""
    items = [
        Item("vertebrae_L3", BoxUnion((
            Box((0, 0, 0), (28, 24, 20)), Box((21, 6, 0), (14, 9, 12)),
            Box((-21, 6, 0), (14, 9, 12)), Box((0, 20, 0), (8, 20, 12)),
        )), 100.0),
        Item("other_left", Box((24, -20, 0), (12, 8, 20)), 100.0, side="left"),
    ]  # fmt: skip
    size, sagittal = (70, 40, 14), np.array([[0, 0, 1], [1, 0, 0], [0, 1, 0]])
    grid = make_grid(size, (1.0, 1.0, 4.0), centre=(8.0, 0.0, 0.0), direction=sagittal)
    render("cut", items, size, grid).save(tmp_path / "given")
    done = run_study(
        tmp_path / "given/image.nii.gz", tmp_path / "run",
        labels_path=tmp_path / "given/labels.nii.gz", table_path=tmp_path / "given/structures.json",
    )  # fmt: skip
    assert done.status == "complete"
    run = RunFolder(tmp_path / "run")
    ids = {"s1": "vertebrae_L3", "s2": "other_left"}
    m = Modelling.create(tmp_path / "ws", run, ids, made_by="test", opened_by="a")
    given = step("complete", end="first", basis="symmetry")
    verdict, kept = m.apply("s1", given, part="more", keep_modelled=True)
    assert (verdict.decision, verdict.reasons, kept) == ("illustration", ["completion_mirror"], True)
    assert (verdict.tier, verdict.modelled_by_ai) == (Tier.D, True)
    assert verdict.basis.kind == "symmetry" and verdict.basis.residual_mm < 1
    item = m.state.parts["s1"]["more"]
    assert item.basis == verdict.basis
    x = read_mesh(m.folder / item.file, item.sha256).points[:, 0]
    assert x.max() <= -20 and x.min() == pytest.approx(-28, abs=1.5)
    # The candidate is judged again from its files, and says the same.
    (again,) = [p for p in verify(run, m.candidate()).parts if p.part == "more"]
    assert (again.decision, again.reasons, again.basis) == ("illustration", verdict.reasons, verdict.basis)
    with pytest.raises(StepRefused, match="reference"):
        m.apply("s1", step("complete", end="first"), part="other")  # there is no reference shape here


# -- the same questions for a short piece as for the long one ------------------------------


def test_a_shorter_piece_is_not_asked_for_more_agreement(tmp_path):
    """A process that leaves the body beside the mid-plane and then crosses it. Cut short it lies on
    one side, but what is missing is still missing in the mirror as well."""
    items = []
    for name, z in (("vertebrae_L2", 28), ("vertebrae_L3", 0), ("vertebrae_L4", -28)):
        solids = [Box((0, 0, z), (28, 24, 20)), Box((21, 6, z), (14, 9, 12)), Box((-21, 6, z), (14, 9, 12))]
        if z:
            solids += [Box((5, 16, z), (6, 9, 12)), Box((0, 23, z), (14, 6, 12))]
        items.append(Item(name, BoxUnion(tuple(solids)), 100.0))
    grid = (110, 70, 23)
    render("hook", items, grid, make_grid(grid, (1.0, 1.0, 4.0))).save(tmp_path / "p")
    run_study(
        tmp_path / "p/image.nii.gz", tmp_path / "run",
        labels_path=tmp_path / "p/labels.nii.gz", table_path=tmp_path / "p/structures.json",
    )  # fmt: skip
    ids = {"s1": "vertebrae_L2", "s2": "vertebrae_L3", "s3": "vertebrae_L4"}
    work = Modelling.create(
        tmp_path / "w", RunFolder(tmp_path / "run"), ids, made_by="t", opened_by="t"
    )
    found = {}
    for reach in (7.0, 25.0):
        v, _ = work.apply("s2", step("infer_neighbour", reach_mm=reach), part="hook")
        found[reach] = v
        assert v.numbers["reach_mm"] <= reach + 0.5
    assert [set(v.basis.agrees) for v in found.values()] == [{"above", "below"}] * 2
    assert found[7.0].numbers["bases_asked"] == found[25.0].numbers["bases_asked"] == 1
    assert "other_bases_disagree" not in found[7.0].reasons + found[25.0].reasons
