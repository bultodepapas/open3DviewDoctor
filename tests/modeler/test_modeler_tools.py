"""The two agents through the one door: what they get, what they may do, and what they cannot."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from modeler_helpers import SPACING, scene

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from tools_helpers import OPEN, build, code, make_workspace, ok

from trasluz.mesh import build_meshes
from trasluz.modeler import sandbox
from trasluz.modeler.evidence import Evidence
from trasluz.modeler.merge import AgentModel
from trasluz.phantoms.generate import Item, render
from trasluz.phantoms.grids import make_grid
from trasluz.phantoms.shapes import Box
from trasluz.tools import Registry
from trasluz.tools.admin import add_phantom

TRUSTED = OPEN.model_copy(
    update={"preapproved": (*OPEN.preapproved, "model_script", "model_submit"), "max_calls": 500}
)
REBUILD = [{"name": "rebuild"}, {"name": "restore_volume"}]


@pytest.fixture(scope="module")
def place(tmp_path_factory):
    root = tmp_path_factory.mktemp("tools")
    workspace = make_workspace(root, [add_phantom(root, "a", scene())], TRUSTED)
    build(Registry(workspace, caller="set-up"))
    return workspace


@pytest.fixture
def agents(place, request):
    """The modeller with an open workspace, and an auditor in a session of its own."""
    name = f"t{abs(hash(request.node.name)) % 10**8}"
    modeller = Registry(place, session=place.session(f"m{name}"), caller="modeller")
    auditor = Registry(place, session=place.session(f"a{name}"), caller="auditor")
    opened = ok(modeller.call("model_open", {"report_id": report(modeller)}))
    return modeller, auditor, opened["workspace_id"]


def report(registry):
    return ok(registry.call("list_studies"))["studies"][0]["latest"]["report_id"]


def apply(registry, space, ids, operations, **more):
    given = {"workspace_id": space, "structure_ids": ids, "operations": operations, **more}
    return registry.call("model_apply", given)


def audit(registry, space, *decisions):
    keys = ("structure_id", "decision", "reasons")
    items = [dict(zip(keys, d, strict=False)) for d in decisions]
    return registry.call("audit_decide", {"workspace_id": space, "decisions": items})


def test_opening_again_returns_the_same_workspace(agents):
    modeller, _, space = agents
    again = ok(modeller.call("model_open", {"report_id": report(modeller)}))
    assert again["workspace_id"] == space
    new = ok(modeller.call("model_open", {"report_id": report(modeller), "start_new": True}))
    assert new["workspace_id"] != space
    block, *_, tube = new["structures"]
    assert block["name"]["en"] == "block" and block["interval_mm"] == 4.0 and block["pieces"] == 1
    assert tube["cut_by_scan"] and not block["cut_by_scan"]
    assert block["scan_pixel_mm"] == block["reading_pixel_mm"] == 1.0 and "pixel_mm" not in block


def test_the_two_pixels_are_not_confused(agents, monkeypatch):
    """The structures may have been found on a coarser grid than the scan's."""
    from dataclasses import replace

    from trasluz.modeler.rundir import RunFolder

    modeller, _, _ = agents
    fine = RunFolder.evidence
    monkeypatch.setattr(RunFolder, "evidence", lambda r, k: replace(fine(r, k), pixel_mm=1.5))
    given = {"report_id": report(modeller)}
    block = ok(modeller.call("model_open", given))["structures"][0]
    assert (block["scan_pixel_mm"], block["reading_pixel_mm"]) == (1.0, 1.5)


def test_the_list_of_operations_is_whole(agents):
    modeller, _, _ = agents
    out = ok(modeller.call("model_operations"))
    names = [o["name"] for o in out["operations"]]
    assert {"rebuild", "fair", "tube", "bridge", "ghost", "remesh"} <= set(names)
    bases = {f"inferred_{b}" for b in ("reference_shape", "symmetry", "neighbour", "drawn")}
    assert set(out["limits"]) == {
        "measured", "modelled", "illustration", "completion", "inferred", *bases
    }  # fmt: skip
    assert "workshop.save" in out["script_help"]


def test_steps_are_judged_at_once_and_a_rejected_one_changes_nothing(agents):
    modeller, _, space = agents
    out = ok(apply(modeller, space, ["s1", "s2"], REBUILD))
    assert [r["decision"]["code"] for r in out["results"]] == ["measured", "measured"]
    assert all(r["kept"]["code"] == "kept" and r["readings"] for r in out["results"])
    out = ok(apply(modeller, space, ["s4"], [{"name": "tube"}]))
    assert out["results"][0]["decision"]["code"] == "modelled"
    assert out["results"][0]["kept"]["code"] == "not_kept_estimate"
    out = ok(apply(modeller, space, ["s4"], [{"name": "bridge"}], part="bridge1"))
    assert out["results"][0]["kept"]["code"] == "not_kept_estimate"
    assert "nobody asked" in out["results"][0]["kept"]["text"]["en"]
    status = ok(modeller.call("model_status", {"workspace_id": space}))
    assert status["changed_parts"] == ["s1 main", "s2 main"] and status["submissions"] == 0
    undone = ok(modeller.call("model_undo", {"workspace_id": space, "structure_id": "s1"}))
    assert (undone["structure_id"], undone["part"], undone["changed"]) == ("s1", "main", True)
    parts = ok(modeller.call("model_verify", {"workspace_id": space}))["parts"]
    assert [p["structure_id"] for p in parts] == ["s2"] and len(parts[0]["readings"]) >= 10


def test_the_hold_out_test_changes_nothing(agents):
    modeller, _, space = agents
    out = ok(apply(modeller, space, ["s1", "s5"], REBUILD, hold_out=True))
    first = out["held_out"][0]
    assert first["error_mm"] > 0 and first["better"] == (
        first["error_mm"] < 0.97 * first["pipeline_error_mm"]
    )
    assert not ok(modeller.call("model_verify", {"workspace_id": space}))["parts"]
    wrong = apply(modeller, space, ["s1"], [{"name": "fair"}], hold_out=True)
    assert wrong["error"]["details"]["reason"]["code"] == "start_with_rebuild"
    # The result is remembered with the part that was filled this way.
    part = ok(apply(modeller, space, ["s1"], REBUILD))["results"][0]
    assert part["held_out"] == first


def test_a_step_says_what_it_gained(agents):
    modeller, _, space = agents
    part = ok(apply(modeller, space, ["s3"], [{"name": "fair"}]))["results"][0]
    rough = next(r for r in part["readings"] if r["number"] == "roughness_deg")
    gained = "smoother" in [g["code"] for g in part["gains"]]
    assert rough["value"] > 0 and gained == (rough["value"] <= 0.95 * rough["before"])


def test_what_cannot_run_is_said_with_a_code(agents, monkeypatch):
    modeller, _, space = agents
    assert code(apply(modeller, space, ["s99"], REBUILD)) == "unknown_structure"
    assert code(apply(modeller, space, ["s1"], [{"name": "polish"}])) == "invalid_arguments"
    wrong = apply(modeller, space, ["s1"], [{"name": "fair", "parameters": {"steps": 9000}}])
    assert code(wrong) == "step_refused"
    assert wrong["error"]["details"]["reason"]["code"] == "bad_parameter"
    monkeypatch.setattr(sandbox, "blender", lambda: None)
    wrong = apply(modeller, space, ["s1"], [{"name": "remesh"}])
    assert wrong["error"]["details"]["reason"]["code"] == "no_sandbox"
    out = ok(apply(modeller, space, ["s1", "s4"], [{"name": "bridge"}], part="b1"))
    assert [r["structure_id"] for r in out["refused"]] == ["s1"]
    assert [r["structure_id"] for r in out["results"]] == ["s4"]


def test_a_script_is_refused_without_a_sandbox(agents, monkeypatch):
    modeller, _, space = agents
    monkeypatch.setattr(sandbox, "contained", lambda: False)
    monkeypatch.delenv(sandbox.UNSAFE, raising=False)
    given = {"workspace_id": space, "structure_ids": ["s1"], "code": "import workshop"}
    refused = modeller.call("model_script", given)
    assert refused["error"]["details"]["reason"]["code"] == "no_sandbox"
    refused = modeller.call("model_script", given | {"code": "import os"})
    assert refused["error"]["details"]["reason"]["code"] == "script_refused"


def test_a_script_and_handing_in_need_a_person(place):
    asked = []
    careful = Registry(
        place, session=place.session("careful"), policy=OPEN,
        approver=lambda r: asked.append(r) or False,
    )  # fmt: skip
    space = ok(careful.call("model_open", {"report_id": report(careful)}))["workspace_id"]
    ok(apply(careful, space, ["s1"], REBUILD))  # the library needs nobody
    script = {"workspace_id": space, "structure_ids": ["s1"], "code": "print('to be read')"}
    assert code(careful.call("model_script", script)) == "approval_required"
    assert code(careful.call("model_submit", {"workspace_id": space})) == "approval_required"
    assert [r.tool for r in asked] == ["model_script", "model_submit"]
    assert asked[0].arguments["code"] == "print('to be read')"  # the person sees what would run


def test_the_whole_way_from_a_step_to_an_audited_model(agents, place):
    modeller, auditor, space = agents
    ok(apply(modeller, space, ["s1", "s2", "s3"], REBUILD))
    handed = ok(modeller.call("model_submit", {"workspace_id": space}))
    assert handed["counts"]["measured"] == 3 and handed["audit"]["code"] == "not_audited"
    (folder,) = place.private.glob("runs/*/out/agent")
    assert AgentModel.load(folder).changed

    got = ok(auditor.call("audit_get", {"report_id": report(auditor)}))
    assert [p["structure_id"] for p in got["parts"]] == ["s1", "s2", "s3"] and got["round"] == 1
    assert got["parts"][0]["made_with"][0].startswith("rebuild reach=0.5")
    theirs = got["workspace_id"]
    out = ok(audit(auditor, theirs, ("s1", "no_objection"), ("s2", "correct", ["no_benefit"])))
    assert out["not_yet"] == ["s3 main"] and out["audit"]["code"] == "correction_wanted"
    model = AgentModel.load(folder)
    assert {s.key: s.shown for s in model.structures}["ball_left"] == "measured"

    # The modeller sees the request, changes the part and hands in again.
    status = ok(modeller.call("model_status", {"workspace_id": space}))
    assert [(a["structure_id"], a["decision"]) for a in status["asked"]] == [("s2", "correct")]
    ok(apply(modeller, space, ["s2"], [{"name": "rebuild"}, {"name": "fair"}]))
    again = ok(modeller.call("model_submit", {"workspace_id": space}))
    assert again["counts"]["rejected"] == 0 and again["corrected"] == ["s2 main"]
    assert again["audit"]["code"] == "not_audited", "the auditor has not seen the new part"
    status = ok(modeller.call("model_status", {"workspace_id": space}))
    assert not status["asked"] and all(p["used"] for p in status["version"])

    stale = audit(auditor, theirs, ("s2", "no_objection"))
    assert stale["error"]["details"]["reason"]["code"] == "submission_changed"
    got = ok(auditor.call("audit_get", {"report_id": report(auditor)}))
    assert got["round"] == 2
    assert [p["structure_id"] for p in got["parts"] if "earlier" in p] == ["s1"]
    before = {p["structure_id"]: p["asked_before"] for p in got["parts"] if "asked_before" in p}
    assert {i: b["decision"] for i, b in before.items()} == {"s2": "correct"}
    done = ok(audit(auditor, theirs, ("s2", "no_objection"), ("s3", "care", ["close_to_limit"])))
    assert done["audit"]["code"] == "lowered" and not done["not_yet"]
    model = AgentModel.load(folder)
    assert all(s.shown == "agent" for s in model.structures if s.parts)


def test_a_rejected_part_stays_out_until_it_was_looked_at_again(agents):
    modeller, auditor, space = agents

    def look():
        return ok(auditor.call("audit_get", {"report_id": report(auditor)}))["workspace_id"]

    def version():
        (part,) = ok(modeller.call("model_status", {"workspace_id": space}))["version"]
        return part["used"], [r["code"] for r in part["reasons"]], part["as_in_workspace"]

    ok(apply(modeller, space, ["s1"], REBUILD))
    ok(modeller.call("model_submit", {"workspace_id": space}))
    assert version() == (True, [], True)
    ok(audit(auditor, look(), ("s1", "reject", ["no_benefit"])))
    assert version() == (False, ["auditor_rejected"], True)
    (part,) = ok(modeller.call("model_status", {"workspace_id": space}))["version"]
    assert part["decision"]["text"]["en"].startswith("The second agent objected"), "not the scripts"
    ok(apply(modeller, space, ["s1"], [{"name": "rebuild"}, {"name": "fair"}]))
    status = ok(modeller.call("model_status", {"workspace_id": space}))
    assert status["not_handed_in"] == ["s1 main"] and version()[2] is False
    for _ in range(2):  # handing it in twice changes nothing
        handed = ok(modeller.call("model_submit", {"workspace_id": space}))
        assert [r["code"] for r in handed["not_used"][0]["reasons"]] == ["auditor_rejected_before"]
        assert not handed["corrected"]
    ok(audit(auditor, look(), ("s1", "no_objection")))
    assert version() == (True, [], True)
    status = ok(modeller.call("model_status", {"workspace_id": space}))
    assert status["audit"]["code"] == "no_objection" and not status["not_handed_in"]
    ok(modeller.call("model_undo", {"workspace_id": space, "structure_id": "s1"}))
    status = ok(modeller.call("model_status", {"workspace_id": space}))
    assert status["not_handed_in"] == ["s1 main"] and not status["changed_parts"]


def test_the_status_says_when_the_version_is_from_another_workspace(agents):
    modeller, _, space = agents
    ok(apply(modeller, space, ["s1"], REBUILD))
    ok(modeller.call("model_submit", {"workspace_id": space}))
    new = {"report_id": report(modeller), "start_new": True}
    other = ok(modeller.call("model_open", new))["workspace_id"]
    ok(apply(modeller, other, ["s2"], REBUILD))
    ok(modeller.call("model_submit", {"workspace_id": other}))
    status = ok(modeller.call("model_status", {"workspace_id": space}))
    assert status["version"] == [] and status["not_handed_in"] == ["s1 main"]


def test_the_auditor_gets_what_a_script_can_state(agents):
    modeller, auditor, space = agents
    ok(apply(modeller, space, ["s2"], REBUILD))
    ok(apply(modeller, space, ["s4"], [{"name": "bridge"}], part="bridge1", keep_modelled=True))
    ok(modeller.call("model_submit", {"workspace_id": space}))
    got = ok(auditor.call("audit_get", {"report_id": report(auditor)}))
    ball, bridge = got["parts"]
    assert ball["interval_mm"] == 4.0 and ball["pieces"] == ball["pieces_joined"] == 1
    pair = ball["pair"]
    assert (pair["structure_id"], pair["pieces"], pair["made_with"]) == ("s3", 1, [])
    assert "pair_treated_differently" in ball["signs"]
    assert (bridge["pieces"], bridge["pieces_joined"]) == (2, 1) and "pair" not in bridge
    assert bridge["signs"] == ["doubtful_join"]
    assert [g["code"] for g in bridge["gains"]] == ["joins_pieces"]
    gap = {r["number"]: r["value"] for r in bridge["readings"]}
    assert gap["gap_mm"] == 8 and gap["gap_empty_slices"] == 1 and gap["smaller_piece_voxels"] > 0
    explained = {n["code"] for n in got["numbers"]}
    assert explained == {r["number"] for p in got["parts"] for r in p["readings"]}
    assert set(ball["signs"]) <= {r["code"] for r in got["reasons"]}
    theirs = got["workspace_id"]
    done = ("s4", "care", ["doubtful_join"])
    items = [{"structure_id": done[0], "part": "bridge1", "decision": done[1], "reasons": done[2]}]
    ok(auditor.call("audit_decide", {"workspace_id": theirs, "decisions": items}))


def test_the_auditor_sees_what_was_asked_for_and_what_is_gone(agents):
    modeller, auditor, space = agents

    def look():
        ok(modeller.call("model_submit", {"workspace_id": space}))
        return ok(auditor.call("audit_get", {"report_id": report(auditor)}))

    ok(apply(modeller, space, ["s1", "s2"], REBUILD))
    ok(apply(modeller, space, ["s4"], [{"name": "bridge"}], part="b1", keep_modelled=True))
    ok(apply(modeller, space, ["s5"], [{"name": "ghost"}], part="g1", keep_modelled=True))
    got = look()
    asked = {(p["structure_id"], p["part"]): p.get("kept_on_request") for p in got["parts"]}
    assert asked == {
        ("s1", "main"): None,
        ("s2", "main"): None,
        ("s4", "b1"): True,
        ("s5", "g1"): True,
    }
    ghost = next(p for p in got["parts"] if p["kind"] == "ghost")
    assert ghost["gains"] == [] and "no_benefit" not in ghost["signs"], (
        "nothing to gain is expected"
    )
    assert got["withdrawn"] == []
    decided = [("s1", "no_objection"), ("s2", "correct", ["no_benefit"])]
    ok(audit(auditor, got["workspace_id"], *decided))

    ok(modeller.call("model_undo", {"workspace_id": space, "structure_id": "s2"}))
    got = look()
    assert "s2" not in [p["structure_id"] for p in got["parts"]]
    (gone,) = got["withdrawn"]
    assert (gone["structure_id"], gone["part"], gone["decision"]) == ("s2", "main", "correct")
    assert [r["code"] for r in gone["reasons"]] == ["no_benefit"]
    assert code(audit(auditor, got["workspace_id"], ("s2", "no_objection"))) == "unknown_part"

    ok(apply(modeller, space, ["s2"], REBUILD))
    got = look()  # it came back
    assert got["withdrawn"] == [] and "s2" in [p["structure_id"] for p in got["parts"]]


def test_the_status_says_whether_an_audit_has_begun(agents):
    modeller, auditor, space = agents

    def status():
        out = ok(modeller.call("model_status", {"workspace_id": space}))
        return out.get("audit", {}).get("code"), out.get("audit_opened")

    ok(apply(modeller, space, ["s1"], REBUILD))
    assert status() == (None, None)
    handed = ok(modeller.call("model_submit", {"workspace_id": space}))
    assert handed["audit"]["code"] == "not_audited" and status() == ("not_audited", False)
    got = ok(auditor.call("audit_get", {"report_id": report(auditor)}))
    assert status() == ("not_audited", True)
    ok(audit(auditor, got["workspace_id"], ("s1", "no_objection")))
    assert status() == ("no_objection", True)
    ok(modeller.call("model_submit", {"workspace_id": space}))
    assert status() == ("no_objection", False), "the same part, and nobody has read the new version"


def test_cut_by_scan_is_about_the_slices_and_partial_about_every_edge(agents):
    """The report's 'partial' comes from the mesh, which looks at all six faces of the grid."""
    modeller, _, _ = agents
    opened = ok(modeller.call("model_open", {"report_id": report(modeller)}))["structures"]
    told = ok(modeller.call("get_report", {"report_id": report(modeller)}))["structures"]
    by_slices = {x["structure_id"]: x["cut_by_scan"] for x in opened}
    assert by_slices == {x["id"]: x["partial"] for x in told}, "here only the slices cut anything"

    grid = (40, 40, 9)
    at_the_side = Item("block", Box((-20, 0, 0), (20, 10, 12)), 100.0)
    phantom = render("at_the_side", [at_the_side], grid, make_grid(grid, SPACING))
    (mesh,) = build_meshes(phantom.labels, phantom.table).meshes.values()
    evidence = Evidence.of(phantom.labels, phantom.table.structures[0].label, 2)
    first, last = evidence.scan_ends
    assert mesh.touches_scan_edge and first < evidence.slices[0] and evidence.slices[-1] < last


def test_corrections_end_after_two_rounds(agents):
    modeller, auditor, space = agents
    ok(apply(modeller, space, ["s1"], REBUILD))
    for n in (1, 2, 3):
        ok(modeller.call("model_submit", {"workspace_id": space}))
        got = ok(auditor.call("audit_get", {"report_id": report(auditor)}))
        assert (got["round"], got["rounds"]) == (n, 3)
        said = audit(auditor, got["workspace_id"], ("s1", "correct", ["no_benefit"]))
        if n < 3:
            ok(said)
        else:
            assert code(said) == "last_audit_round"
    assert ok(audit(auditor, got["workspace_id"], ("s1", "reject", ["no_benefit"])))
    assert ok(modeller.call("model_status", {"workspace_id": space}))["audit"]["code"] == "lowered"


def test_on_an_unchanged_part_a_decision_only_becomes_more_careful(agents):
    modeller, auditor, space = agents

    def look():
        ok(modeller.call("model_submit", {"workspace_id": space}))
        return ok(auditor.call("audit_get", {"report_id": report(auditor)}))

    def used():
        (part,) = ok(modeller.call("model_status", {"workspace_id": space}))["version"]
        return part["used"]

    ok(apply(modeller, space, ["s1"], REBUILD))
    first = ok(audit(auditor, look()["workspace_id"], ("s1", "correct", ["no_benefit"])))
    assert first["kept_earlier"] == [] and not used()

    got = look()  # handed in again as it was
    assert got["parts"][0]["earlier"]["decision"] == "correct"
    for milder in (("s1", "no_objection"), ("s1", "care", ["close_to_limit"])):
        said = ok(audit(auditor, got["workspace_id"], milder))
        assert said["kept_earlier"] == ["s1 main"] and said["audit"]["code"] == "correction_wanted"
        assert not used(), "an objection ends when the part was changed, not when a model relents"
    status = ok(modeller.call("model_status", {"workspace_id": space}))
    assert [(a["decision"], a["reasons"][0]["code"]) for a in status["asked"]] == [
        ("correct", "no_benefit")
    ]

    said = ok(audit(auditor, got["workspace_id"], ("s1", "reject", ["no_benefit"])))
    assert said["kept_earlier"] == [] and said["audit"]["code"] == "lowered" and not used()

    ok(apply(modeller, space, ["s1"], [{"name": "rebuild"}, {"name": "fair"}]))
    said = ok(audit(auditor, look()["workspace_id"], ("s1", "no_objection")))
    assert said["kept_earlier"] == [] and said["audit"]["code"] == "no_objection" and used()


def test_nobody_audits_their_own_work(agents):
    modeller, auditor, space = agents
    ok(apply(modeller, space, ["s1"], REBUILD))
    ok(modeller.call("model_submit", {"workspace_id": space}))
    assert code(modeller.call("audit_get", {"report_id": report(modeller)})) == "own_work"
    assert code(audit(modeller, space, ("s1", "no_objection"))) == "own_work"
    assert code(audit(auditor, space, ("s1", "no_objection"))) == "unknown_id"
    theirs = ok(auditor.call("audit_get", {"report_id": report(auditor)}))["workspace_id"]
    assert code(audit(auditor, theirs, ("s5", "no_objection"))) == "unknown_part"
    assert code(audit(auditor, theirs, ("s1", "reject"))) == "invalid_arguments"  # no reason


def test_nothing_to_audit(place):
    fresh = Registry(place, session=place.session("fresh"))
    space = ok(fresh.call("model_open", {"report_id": report(fresh)}))["workspace_id"]
    handed = ok(fresh.call("model_submit", {"workspace_id": space}))
    assert not handed["changed"] and handed["note"]["en"].startswith("No change was accepted")


def test_the_answers_hold_no_path_and_no_key_of_the_study(agents, place):
    modeller, auditor, space = agents
    ok(apply(modeller, space, ["s1"], REBUILD))
    ok(modeller.call("model_submit", {"workspace_id": space}))
    answers = [
        modeller.call("model_verify", {"workspace_id": space}),
        modeller.call("model_status", {"workspace_id": space}),
        auditor.call("audit_get", {"report_id": report(auditor)}),
    ]
    text = json.dumps([ok(a) for a in answers])
    run_key = next(place.private.glob("runs/*/run.json")).parent.name
    for hidden in (str(place.root), run_key, "sha256", "null"):
        assert hidden not in text


FAIR = "import workshop\np = workshop.load('s1')\nprint('here')\n"


@pytest.fixture
def scripts(monkeypatch):
    monkeypatch.setattr(sandbox, "contained", lambda: False)
    monkeypatch.setenv(sandbox.UNSAFE, "1")


def test_a_reading_has_its_value_before_the_step(agents):
    modeller, _, space = agents
    named = ("added_max_px", "removed_max_px", "added_changed_px", "removed_changed_px", "volume_change_pct", "outline_p95_px")
    seen = []
    for name in ("rebuild", "fair"):
        (part,) = ok(apply(modeller, space, ["s1"], [{"name": name}]))["results"]
        seen.append({r["number"]: r for r in part["readings"]})
        assert {"value", "before_step"} <= set(seen[-1]["edge_mean_mm"])
        assert all("before_step" in seen[-1][n] for n in named)
    first, second = seen
    assert all(second[n]["before_step"] == first[n]["value"] for n in named)
    assert second["edge_mean_mm"]["before_step"] == first["edge_mean_mm"]["value"]
    (part,) = ok(modeller.call("model_verify", {"workspace_id": space}))["parts"]
    assert not any("before_step" in r for r in part["readings"]), "there is no step to speak of"


def test_a_dry_run_through_the_tools(agents, scripts, monkeypatch):
    from trasluz.tools import modelling

    modeller, _, space = agents
    given = {"workspace_id": space, "structure_ids": ["s1"], "dry_run": True}
    good = FAIR + "workshop.save('s1', *workshop.run(p, 'fair'))"
    monkeypatch.setattr(modelling, "MAX_DRY_RUNS", 2)
    before = ok(modeller.call("model_status", {"workspace_id": space}))
    out = ok(modeller.call("model_script", given | {"code": good}))
    (part,) = out["results"]
    assert (part["decision"]["code"], part["kept"]["code"]) == ("measured", "dry_kept")
    assert (out["dry_run"], out["dry_runs_left"], out["printed"]) == (True, 1, "here")
    failed = modeller.call("model_script", given | {"code": FAIR})
    assert failed["error"]["details"]["reason"]["code"] == "nothing_saved"
    assert failed["error"]["details"]["printed"] == "here"
    assert ok(modeller.call("model_status", {"workspace_id": space})) == before
    assert code(modeller.call("model_script", given | {"code": good})) == "dry_run_budget_exhausted"
    both = modeller.call("model_script", given | {"code": good, "hold_out": True})
    assert code(both) == "invalid_arguments"
    real = ok(modeller.call("model_script", given | {"code": good, "dry_run": False}))
    assert real["results"][0]["kept"]["code"] == "kept" and "dry_run" not in real
