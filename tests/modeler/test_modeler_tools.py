"""The two agents through the one door: what they get, what they may do, and what they cannot."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from modeler_helpers import scene

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from tools_helpers import OPEN, build, code, make_workspace, ok

from trasluz.modeler import sandbox
from trasluz.modeler.merge import AgentModel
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


def test_the_list_of_operations_is_whole(agents):
    modeller, _, _ = agents
    out = ok(modeller.call("model_operations"))
    names = [o["name"] for o in out["operations"]]
    assert {"rebuild", "fair", "tube", "bridge", "ghost", "remesh"} <= set(names)
    assert set(out["limits"]) == {"measured", "modelled", "illustration"}
    assert "workshop.save" in out["script_help"]


def test_steps_are_judged_at_once_and_a_rejected_one_changes_nothing(agents):
    modeller, _, space = agents
    out = ok(apply(modeller, space, ["s1", "s2"], REBUILD))
    assert [r["decision"]["code"] for r in out["results"]] == ["measured", "measured"]
    assert all(r["kept"]["code"] == "kept" and r["readings"] for r in out["results"])
    out = ok(apply(modeller, space, ["s4"], [{"name": "tube"}]))
    assert out["results"][0]["decision"]["code"] == "modelled"
    assert out["results"][0]["kept"]["code"] == "not_kept"
    status = ok(modeller.call("model_status", {"workspace_id": space}))
    assert status["changed_parts"] == ["s1 main", "s2 main"] and status["submissions"] == 0
    ok(modeller.call("model_undo", {"workspace_id": space, "structure_id": "s1"}))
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
    assert again["counts"]["rejected"] == 1, "stays out until the auditor has looked again"

    got = ok(auditor.call("audit_get", {"report_id": report(auditor)}))
    assert got["round"] == 2
    assert [p["structure_id"] for p in got["parts"] if "earlier" in p] == ["s1"]
    done = ok(audit(auditor, theirs, ("s2", "no_objection"), ("s3", "care", ["close_to_limit"])))
    assert done["audit"]["code"] == "lowered" and not done["not_yet"]
    model = AgentModel.load(folder)
    assert all(s.shown == "agent" for s in model.structures if s.parts)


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
