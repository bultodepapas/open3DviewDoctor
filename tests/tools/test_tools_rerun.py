"""A stop holds until a person looks past it, whatever arguments the agent tries."""

import json
import threading

import pytest
from tools_helpers import OPEN, codes, log, make_workspace, ok

from trasluz.phantoms import chiral_block
from trasluz.run import RunResult
from trasluz.tools import FileApprovals, Registry
from trasluz.tools.admin import add_phantom, swapped_trunk
from trasluz.tools.admin import main as admin

OTHER = {"stack_id": "s01-1", "task": "total"}


@pytest.fixture
def stopped(tmp_path):
    """A registry whose only study was stopped, with a standing approval for builds."""
    workspace = make_workspace(tmp_path, [add_phantom(tmp_path, "b", swapped_trunk())])
    registry = Registry(workspace, approver=FileApprovals(workspace))
    study = ok(registry.call("list_studies"))["studies"][0]["study_id"]
    return registry, study, ok(registry.call("build_model", {"study_id": study}))


def test_other_arguments_give_the_earlier_stop_again(stopped, capsys):
    registry, study, first = stopped
    out = ok(registry.call("build_model", {"study_id": study, **OTHER}))
    assert (out["status"], out["report_id"]) == ("stopped", first["report_id"])
    assert out["note"]["code"] == "already_stopped"
    assert out["reasons"] == first["reasons"]
    # The standing approval did not cover it, and the person sees what was stopped and why.
    assert log(registry.workspace)[-1]["approval"] == "denied"
    (waiting,) = FileApprovals(registry.workspace).pending()
    assert waiting["approval_id"] == out["new_run_approval_id"]
    assert "Left and right could not be trusted" in waiting["earlier_stop"]
    assert admin(["pending", str(registry.workspace.root)]) == 0
    assert "LOOKS PAST AN EARLIER STOP" in capsys.readouterr().out
    assert len(registry.workspace.finished(registry.session.resolve("st", study))) == 1


def test_a_person_can_approve_one_new_run_and_both_reports_stay(stopped):
    registry, study, first = stopped
    asked = ok(registry.call("build_model", {"study_id": study, **OTHER}))
    FileApprovals(registry.workspace).grant(asked["new_run_approval_id"])
    out = ok(registry.call("build_model", {"study_id": study, **OTHER}))
    assert (out["status"], "note" in out) == ("stopped", False)
    assert out["report_id"] != first["report_id"] == out["earlier_report_id"]
    assert codes(out["warnings"])[0] == "approved_after_stop"
    item = ok(registry.call("list_studies"))["studies"][0]
    assert item["latest"]["report_id"] == out["report_id"]
    assert [b["report_id"] for b in item["earlier"]] == [first["report_id"]]
    # The grant was good once: the next attempt meets the new stop, under another id.
    third = {"study_id": study, "task": "total"}
    again = ok(registry.call("build_model", third))
    assert again["note"]["code"] == "already_stopped"
    assert again["new_run_approval_id"] != asked["new_run_approval_id"]


def test_the_list_says_how_the_latest_run_ended(stopped):
    registry, _, first = stopped
    latest = ok(registry.call("list_studies"))["studies"][0]["latest"]
    assert (latest["status"], latest["report_id"]) == ("stopped", first["report_id"])
    assert latest["reasons"] == first["reasons"] and latest["status_text"]["es"]


def test_a_refused_run_holds_too(tmp_path):
    def refuse(request):
        return RunResult("refused", "", request.out_dir, None, None, None, {})

    workspace = make_workspace(tmp_path, [add_phantom(tmp_path, "a", chiral_block())])
    registry = Registry(workspace, runner=refuse)
    study = ok(registry.call("list_studies"))["studies"][0]["study_id"]
    assert ok(registry.call("build_model", {"study_id": study}))["status"] == "refused"
    out = ok(registry.call("build_model", {"study_id": study, **OTHER}))
    assert (out["status"], out["note"]["code"]) == ("refused", "already_refused")


def test_a_second_run_waits_for_the_first(tmp_path):
    release, started = threading.Event(), []

    def slow(request):
        started.append(request.task)
        release.wait(30)
        return RunResult("refused", "", request.out_dir, None, None, None, {})

    workspace = make_workspace(tmp_path, [add_phantom(tmp_path, "a", chiral_block())], OPEN)
    registry = Registry(workspace, runner=slow, build_wait_s=0.05)
    study = ok(registry.call("list_studies"))["studies"][0]["study_id"]
    try:
        assert ok(registry.call("build_model", {"study_id": study}))["status"] == "running"
        out = ok(registry.call("build_model", {"study_id": study, **OTHER}))
        assert (out["status"], out["note"]["code"]) == ("running", "another_run")
        assert started == [None]
    finally:
        release.set()
        for t in threading.enumerate():
            if t is not threading.current_thread() and not t.daemon:
                t.join(30)


def test_a_run_record_of_the_earlier_version_can_still_be_read(stopped):
    registry, study, first = stopped
    key = registry.session.resolve("rp", first["report_id"])
    path = registry.workspace.run_dir(key) / "run.json"
    record = json.loads(path.read_text())
    record.pop("after_stop"), record.pop("task")
    path.write_text(json.dumps(record))
    assert ok(registry.call("build_model", {"study_id": study}))["status"] == "stopped"


def test_a_run_gets_the_earlier_runs_of_the_same_study(tmp_path):
    """Those of this workspace, then those the program around the tools knows of."""
    asked, elsewhere = [], tmp_path / "elsewhere"

    def runner(request):
        asked.append(request)
        return RunResult("complete", "", request.out_dir, None, None, None, {})

    entries = [add_phantom(tmp_path, "a", chiral_block()), add_phantom(tmp_path, "c", chiral_block())]
    workspace = make_workspace(tmp_path, entries)
    registry = Registry(workspace, runner=runner, earlier_runs=(elsewhere,))
    one, other = (s["study_id"] for s in ok(registry.call("list_studies"))["studies"])
    for study, more in ((one, {}), (other, {}), (one, {"task": "total"})):
        ok(registry.call("build_model", {"study_id": study, **more}))
    assert [r.earlier_runs for r in asked] == [
        (elsewhere,), (elsewhere,), (asked[0].out_dir, elsewhere)
    ]
