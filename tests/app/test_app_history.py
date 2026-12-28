"""The history of an exam: every run and every version of an agent's on one page, the remarks about
them, and that none of them goes without a person asking for it. Phantoms and invented words only."""

import json
import re
import shutil

from app_helpers import Model, stop, until
from test_app_modelling import GET, decisions, handed_in
from test_app_modelling import audited as audit_ended
from test_app_people import files_with
from test_app_runs import again, example, ready, second_version, wide, window  # noqa: F401

from trasluz.app.files import now
from trasluz.app.job import JOB_FOLDER, OUTCOME
from trasluz.modeler.merge import AgentModel
from trasluz.modeler.versions import versions

HTML = "<img src=x onerror=alert(1)> the left one\nsecond line"


def remark(page, study, run, text, **more):
    return page.ok("POST", f"studies/{study}/runs/{run}/remarks", {"text": text, **more})


def history(page, study):
    return page.ok("GET", f"studies/{study}/history")


def entry(found, run, version=None):
    (one,) = [e for e in found["entries"] if (e["run"], e["version"]) == (run, version)]
    return one


def log(page):
    return [json.loads(line) for line in (page.app.data / "audit.jsonl").read_text().splitlines()]


def idle(page, study):
    until(lambda: not page.app.worker.busy_with(study))


# -- remarks -------------------------------------------------------------------------------------------


def test_remarks_are_added_changed_and_deleted(start):
    page = start()
    study = example(page)
    one = remark(page, study, 1, f"  {HTML}\u202e ")
    assert (one["text"], one["by"], one["label"], one["version"]) == (HTML, "person", None, None)
    two = remark(page, study, 1, "Smoother.", by="developer", label=" Reach\n2 mm ")
    assert (two["by"], two["label"], two["edited"]) == ("developer", "Reach 2 mm", None)
    # Without the number of a run it is about the one that is shown.
    three = page.ok("POST", f"studies/{study}/remarks", {"text": "Third"})
    assert three["run"] == 1 and page.study(study)["runs"][0]["remarks"] == 3

    changed = page.ok("PUT", f"studies/{study}/remarks/{two['id']}", {"text": "Smoother, thinner."})
    assert changed == two | {"text": "Smoother, thinner.", "edited": changed["edited"]}
    assert changed["edited"]
    bare = page.ok("PUT", f"studies/{study}/remarks/{two['id']}", {"label": None})
    assert (bare["label"], bare["text"]) == (None, "Smoother, thinner.")
    page.ok("DELETE", f"studies/{study}/remarks/{three['id']}")

    stop(page.app)
    page = start()
    said = page.ok("GET", f"studies/{study}/remarks")["remarks"]
    assert said == [one, bare] == entry(history(page, study), 1)["remarks"]
    assert page.ok("GET", f"studies/{study}/runs/1/remarks")["remarks"] == said
    assert page.study(study)["remarks"] == 2


def test_what_is_no_remark(start):
    page = start()
    study = example(page)
    path = f"studies/{study}/runs/1/remarks"
    for body, status in (
        ({}, 422),
        ({"text": " \n "}, 422),
        ({"text": "x" * 4001}, 422),
        ({"text": 5}, 400),
        ({"text": "x", "by": "auditor"}, 400),
        ({"text": "x", "label": "x" * 61}, 422),
        ({"text": "x", "version": 1}, 404),  # no agent handed one in
        ({"text": "x", "version": "1"}, 400),
        ({"text": "x", "version": True}, 400),
    ):
        assert page.ask("POST", path, body)[0] == status, body
    assert page.ask("POST", f"studies/{study}/runs/2/remarks", {"text": "x"})[0] == 404
    kept = remark(page, study, 1, "x")["id"]
    assert page.ask("PUT", f"studies/{study}/remarks/{kept}", {})[0] == 400
    assert page.ask("PUT", f"studies/{study}/remarks/{kept}", {"text": ""})[0] == 422
    for method in ("PUT", "DELETE"):
        assert page.ask(method, f"studies/{study}/remarks/{'0' * 12}", {"text": "x"})[0] == 404
    # Like every change: with a session and its token only.
    assert page.ask("POST", path, {"text": "x"}, {"X-CSRF-Token": None})[0] == 403
    page.cookie = None
    for address in (path, f"studies/{study}/history", f"studies/{study}/history?save=1"):
        assert page.ask("GET", address) == (401, {"error": "login_needed"})
    assert files_with(page.app, '"text": "x"') == ["remarks.json"]


def test_remarks_are_in_their_own_file_only_and_never_reach_a_provider(start):
    page = start()
    study = example(page)
    kept = remark(page, study, 1, "Text-canary", label="Label-canary", by="developer")["id"]
    page.ok("PUT", f"studies/{study}/remarks/{kept}", {"text": "Text-canary 2"})
    page.ok("PUT", "settings", {"kind": "standin", "model": "standin"})
    page.ok("POST", f"studies/{study}/chat/consent", {"recipient": "standin (this machine)"})
    steps = [("list_studies", {})], [("get_report", {"report_id": "<report_id>"})], "Done."
    model = Model(page.app.data / "standin", *steps)
    question = {"text": "What is this?", "language": "en", "audience": "patient"}
    page.ok("POST", f"studies/{study}/chat", question)
    chat = page.app.chats.get(study)
    until(lambda: [e["kind"] for e in chat.after(0, 0)].count("done"))
    assert len(model.requests) == 3 and "canary" not in json.dumps(model.requests)
    again(page, study)  # a new run does not take them along either
    saved = page.raw("GET", f"/api/studies/{study}/history?save=1")[2]
    assert b"Text-canary 2" in saved and b"Label-canary" in saved
    assert files_with(page.app, "canary") == ["remarks.json"]
    events = [e for e in log(page) if e["event"].startswith("remark_")]
    assert [e["event"] for e in events] == ["remark_added", "remark_changed"]
    assert events[0]["remark"] == kept and events[0]["by"] == "developer"
    page.ok("DELETE", f"studies/{study}/chat")
    idle(page, study)
    page.ok("DELETE", f"studies/{study}")
    assert files_with(page.app, "canary") == []


def test_a_file_of_remarks_that_cannot_be_read_is_put_aside(start):
    page = start()
    study = example(page)
    remark(page, study, 1, "Before")
    stop(page.app)
    folder = page.app.store.folder(study)
    damaged = (folder / "remarks.json").read_text()[:-20]
    (folder / "remarks.json").write_text(damaged)
    page = start()
    assert page.study(study)["remarks"] == 0
    remark(page, study, 1, "After")
    (aside,) = folder.glob("remarks-unreadable-*.json")
    assert aside.read_text() == damaged


# -- the history ---------------------------------------------------------------------------------------------


def test_the_history_of_two_runs(start):
    page = start()
    study = example(page)
    page.ok("PUT", f"studies/{study}", {"name": "Block", "note": "Own note"})
    again(page, study)
    found = history(page, study)
    assert [e["run"] for e in found["entries"]] == [2, 1] and found["shown"] == 2
    assert (found["study"]["name"], found["study"]["note"]) == ("Block", "Own note")
    second, first = found["entries"]
    assert second["making"]["program"]["version"] and "record" not in second["making"]
    assert second["counts"] == page.study(study)["result"]["counts"]
    assert second["settings"]["run"] == 1 and second["settings"]["same_recipe"] is True
    assert first["settings"] is None and first["beside"] is None
    assert second["beside"] == {"run": 1, "version": None, "measured": None}  # nobody asked yet

    page.ok("GET", f"studies/{study}/comparison?a=1&b=2")
    measured = entry(history(page, study), 2)["beside"]["measured"]
    assert (measured["measured"], measured["identical"], measured["largest"]) == (4, 4, None)
    assert (measured["only_a"], measured["only_b"]) == (0, 0)

    # A setting that differs is named with both values.
    (out,) = page.app.store.folder(study).glob("runs/2/private/runs/*/out")
    ended = json.loads((out / "run.json").read_text())
    ended["making"]["program"]["revision"] = "f" * 40
    (out / "run.json").write_text(json.dumps(ended))
    changed = entry(history(page, study), 2)
    assert changed["making"]["program"]["revision"] == "fffffff"
    (one,) = [d for d in changed["settings"]["differences"] if d["field"] == "program.revision"]
    assert one["b"] == "f" * 40 and one["a"] != one["b"]
    assert changed["beside"]["measured"] is None  # the file changed, so it holds no more


def test_the_history_can_be_taken_away_as_one_file(start):
    page = start()
    study = example(page)
    again(page, study)
    page.ok("GET", f"studies/{study}/comparison?a=1&b=2")
    remark(page, study, 1, HTML)
    status, headers, data = page.raw("GET", f"/api/studies/{study}/history?save=1")
    assert status == 200 and headers["Content-Disposition"].endswith('"history-exam-1.json"')
    whole = json.loads(data)
    assert whole["format"] == 1 and whole["exported_at"] and whole["program_version"]
    assert entry(whole, 1)["making"]["record"]["run_id"]
    assert entry(whole, 1)["remarks"][0]["text"] == HTML
    assert len(entry(whole, 2)["beside"]["measured"]["structures"]) == 4
    assert str(page.app.data) not in data.decode()
    (line,) = [e for e in log(page) if e["event"] == "download"]
    assert {k: line[k] for k in line if k != "time"} == {
        "event": "download",
        "study": study,
        "what": "history",
    }


def test_every_version_of_an_agent_has_its_place(ready):  # noqa: F811
    page, study = ready
    handed_in(page, study, GET, decisions(("s2", "main", "reject", ["no_benefit"])), "Done.")
    audit_ended(page, study)
    second_version(page, study)
    found = history(page, study)
    assert [(e["run"], e["version"]) for e in found["entries"]] == [(1, 2), (1, 1), (1, None)]
    second, first, _ = found["entries"]
    assert first["modellers"] == [{"provider": "standin", "model": "standin"}]
    assert first["counts"]["rejected"] == 1 and first["audit"] == "lowered"
    assert first["beside"]["version"] is None and second["beside"]["version"] == 1
    assert first["same_instructions"] is None and second["same_instructions"] is True

    # What the second agent took away is still there, as it was handed in.
    assert first["changed"] is False
    assert first["handed_in"]["taken_away"] == 1 and first["handed_in"]["changed"]

    def shown(pick):
        record = page.raw("GET", f"/view/{study}/{pick}/study/agent/agent-model.json")
        return record[0], record[0] == 200 and {
            s["key"]: s["shown"] for s in json.loads(record[2])["structures"]
        }

    status, before = shown("1.1h")
    assert status == 200 and before["ball_left"] == "agent"
    assert page.raw("GET", f"/view/{study}/1.1h/study/agent/model-agent.glb")[2][:4] == b"glTF"
    assert shown("1.1")[0] == 404 and shown("1.3h")[0] == 404 and shown("1h")[0] == 404
    assert page.ask("GET", f"studies/{study}/comparison?a=1.1h&b=1.2")[0] == 409

    about = remark(page, study, 1, "Too smooth", version=2)
    assert entry(history(page, study), 1, 2)["remarks"] == [about]
    assert entry(history(page, study), 1)["remarks"] == []
    page.ok("GET", f"studies/{study}/comparison?a=1.1&b=1.2")
    page.ok("GET", f"studies/{study}/comparison?a=1&b=1.1")
    found = history(page, study)
    assert entry(found, 1, 2)["beside"]["measured"]["a"] == {"run": 1, "version": 1}
    assert entry(found, 1, 1)["beside"]["measured"]["b"] == {"run": 1, "version": 1}
    whole = json.loads(page.raw("GET", f"/api/studies/{study}/history?save=1")[2])
    (part,) = entry(whole, 1, 2)["parts"]
    assert (part["structure"], part["decision"]) == ("ball_right", "measured")
    assert entry(whole, 1, 2)["modelled_with"][0]["instructions_sha256"]
    assert [s["script"] for s in part["steps"]] == ["rebuild", "restore_volume"]

    # One that this program cannot read is named, not left out.
    (out,) = page.app.store.folder(study).glob("private/runs/*/out")
    (versions(out)[1] / "agent-model.json").write_text("{}")
    found = history(page, study)
    assert entry(found, 1, 1)["readable"] is False and entry(found, 1, 2)["readable"]
    (run,) = page.ok("GET", f"studies/{study}/runs")["runs"]  # and the list still answers
    assert [v["version"] for v in run["making"]["agent_versions"]] == [2]


def test_a_study_from_before_there_were_remarks(start):
    page = start()
    study = example(page)
    again(page, study)
    stop(page.app)
    path = page.app.store.folder(study) / "study.json"
    record = json.loads(path.read_text())
    del record["deleted"]
    path.write_text(json.dumps(record))
    page = start()
    found = history(page, study)
    assert [e["run"] for e in found["entries"]] == [2, 1] and found["unlisted_runs"] == []
    remark(page, study, 2, "Now there are")
    assert page.study(study)["remarks"] == 1


def test_a_run_that_waits_or_failed_is_in_the_history_too(start):
    page = start(worker=False)
    study = page.ok("POST", "studies/example")["id"]
    page.app.store.update(study, state="failed", error={"kind": "crashed"}, finished=now())
    page.ok("POST", f"studies/{study}/again", {})
    second, first = history(page, study)["entries"]
    assert (second["state"], first["state"]) == ("queued", "failed")
    assert second["settings"] is None and second["beside"] is None
    assert remark(page, study, 1, "It fell over")["run"] == 1


# -- nothing is lost ------------------------------------------------------------------------------------------


def test_a_run_with_remarks_goes_only_if_the_request_says_so(start):
    page = start()
    study = example(page)
    again(page, study)
    again(page, study)
    remark(page, study, 1, "One")
    remark(page, study, 2, "Two")
    page.ok("GET", f"studies/{study}/comparison?a=1&b=2")
    page.ok("GET", f"studies/{study}/comparison?a=2&b=3")
    idle(page, study)
    refused = page.ask("DELETE", f"studies/{study}/runs/1")
    assert refused == (409, {"error": "run_has_remarks", "remarks": 1})
    assert page.ask("DELETE", f"studies/{study}/runs/1?remarks=keep")[0] == 409
    page.ok("DELETE", f"studies/{study}/runs/1?remarks=delete")
    assert [r["text"] for r in page.ok("GET", f"studies/{study}/remarks")["remarks"]] == ["Two"]
    # What was measured between two others is still there.
    assert entry(history(page, study), 3)["beside"]["measured"]["measured"] == 4
    assert entry(history(page, study), 2)["beside"] is None
    page.ok("DELETE", f"studies/{study}/runs/3")  # nobody wrote about it


def test_only_folders_of_deleted_runs_are_cleaned_up(start):
    """A record that was put back from a copy knows less than there is on the disk."""
    page = start()
    study = example(page)
    folder = page.app.store.folder(study)
    copy = (folder / "study.json").read_text()
    again(page, study)
    idle(page, study)
    stop(page.app)
    (folder / "study.json").write_text(copy)
    page = start()
    (model,) = folder.glob("runs/2/private/runs/*/out/model.glb")
    before = model.read_bytes()
    found = history(page, study)
    assert [e["run"] for e in found["entries"]] == [1] and found["unlisted_runs"] == [2]
    assert [e["run"] for e in log(page) if e["event"] == "run_folder_unlisted"] == [2]
    assert again(page, study)["run"] == 3  # and the next run does not take its place
    assert model.read_bytes() == before


def test_a_run_that_has_a_result_is_not_built_over(ready):  # noqa: F811
    page, study = ready
    handed_in(page, study, GET, decisions(("s2", "main", "no_objection")), "Done.")
    audit_ended(page, study)
    result = page.study(study)["result"]
    (out,) = page.app.store.folder(study).glob("private/runs/*/out")
    before = AgentModel.load(versions(out)[1])
    idle(page, study)
    page.app.store.update(study, state="queued", queued=now(), result=None, run=None)
    page.app.worker.wake()
    said = page.wait(study, "complete", "failed")
    assert said["state"] == "complete" and said["result"] == result
    assert AgentModel.load(versions(out)[1]) == before
    assert [e["event"] for e in log(page)].count("job_not_repeated") == 1


def test_a_model_that_was_ready_when_the_power_went_is_a_result(start):
    page = start()
    study = example(page)
    idle(page, study)
    result = page.study(study)["result"]
    stop(page.app)
    folder = page.app.store.folder(study)
    record = json.loads((folder / "study.json").read_text())
    record["runs"][0] |= {"state": "running", "result": None, "run": None, "finished": None}
    (folder / "study.json").write_text(json.dumps(record))
    outcome = json.loads((folder / JOB_FOLDER / OUTCOME).read_text())
    outcome["pictures"] = {"state": "running"}
    (folder / JOB_FOLDER / OUTCOME).write_text(json.dumps(outcome))
    page = start()
    said = page.study(study)
    assert (said["state"], said["result"]) == ("complete", result) and said["viewer"]
    assert said["pictures"] == {"state": "failed", "reason": "interrupted"}


def test_a_later_start_finishes_a_deletion_that_was_cut_short(start):
    page = start()
    study = example(page)
    again(page, study)
    idle(page, study)
    remark(page, study, 2, "Goes with it")
    folder = page.app.store.folder(study)
    shutil.copytree(folder / "runs/2", page.app.data / "copy")
    kept = (folder / "remarks.json").read_text()
    page.ok("DELETE", f"studies/{study}/runs/2?remarks=delete")
    stop(page.app)
    shutil.move(page.app.data / "copy", folder / "runs/2")
    (folder / "remarks.json").write_text(kept)
    page = start()
    assert not (folder / "runs/2").exists() and page.study(study)["remarks"] == 0


# -- the page ----------------------------------------------------------------------------------------------------


def test_the_history_on_the_page(start, window):  # noqa: F811
    page = start()
    page.ok("PUT", "mode", {"mode": "patient"})
    study = example(page)
    again(page, study)
    remark(page, study, 1, HTML, by="developer", label="Reach test")
    w = window(page, f"#/study/{study}")
    w.locator("#exam-toggle").click()
    w.get_by_role("link", name="History", exact=True).first.click()
    w.locator("#timeline > li").nth(1).wait_for()
    assert w.locator("#timeline h2").all_inner_texts() == ["Run 2", "Run 1"]
    first, second = w.locator("#entry-1"), w.locator("#entry-2")
    first.get_by_text("Developer · Reach test").wait_for()
    first.get_by_text("<img src=x onerror=alert(1)> the left one").wait_for()  # as text
    assert w.locator("#timeline img").count() == 0
    second.get_by_text("Made with version").wait_for()
    second.get_by_text("Both were made in the same way").wait_for()
    second.get_by_text("has not been measured yet").wait_for()

    # What is being written survives a change of the language.
    second.get_by_role("button", name="Add a remark").click()
    w.keyboard.type("Rounder than before")
    w.locator("label[lang=es]").click()
    w.get_by_role("heading", name="Historial").wait_for()
    assert w.locator("#new-2-text").input_value() == "Rounder than before"
    w.locator("label[lang=en]").click()
    second.get_by_label("Label, for example").fill("Second try")
    second.get_by_role("button", name="Save", exact=True).click()
    second.get_by_text("Written on this page · Second try").wait_for()
    second.get_by_role("button", name="Edit").click()
    w.keyboard.press("End")
    second.get_by_label("Remark", exact=True).fill("Rounder")
    second.get_by_role("button", name="Save", exact=True).click()
    second.get_by_text("Rounder", exact=True).wait_for()
    second.get_by_text("changed").wait_for()
    (one,) = entry(history(page, study), 2)["remarks"]
    assert (one["text"], one["label"], one["by"]) == ("Rounder", "Second try", "person")
    second.get_by_role("button", name="Delete").click()
    w.get_by_role("button", name="Yes, delete it").click()
    second.locator("li[id^=remark]").wait_for(state="detached")

    # One click: the two models beside each other, and what was measured is then in the history.
    second.get_by_role("link", name="Show beside Run 1").click()
    for n in range(2):
        w.frame_locator("iframe").nth(n).locator("body[data-ready]").wait_for(timeout=60_000)
    w.goto(f"{page.app.url}#/history/{study}")
    second.get_by_text("Measured against Run 1").wait_for()
    second.get_by_text("Surfaces measured: 4, of which the same: 4").wait_for()
    with w.expect_download() as saved:
        w.get_by_role("link", name="Save the history").click()
    assert json.loads(saved.value.path().read_text())["study"]["id"] == study
    first.get_by_role("link", name="Open in the viewer").click()
    w.wait_for_url(f"**/#/study/{study}/1")
    w.frame_locator("iframe").locator("body[data-ready]").wait_for(timeout=60_000)
    assert w.trouble == []


def test_a_run_with_remarks_is_asked_about_twice(start, window):  # noqa: F811
    page = start()
    page.ok("PUT", "mode", {"mode": "professional"})
    study = example(page)
    again(page, study)
    idle(page, study)
    remark(page, study, 1, "Keep this in mind")
    w = window(page, f"#/study/{study}")
    w.get_by_role("tab", name="Runs").click()
    run = w.locator("#run-1")
    run.get_by_role("link", name="Remarks: 1").wait_for()
    drop = run.get_by_role("button", name="Delete this run")
    drop.click()
    w.get_by_text("The remarks about it go too (1).").wait_for()
    w.get_by_role("button", name="Yes, delete it").click()
    w.get_by_text("Do you really want to delete Run 1").wait_for()
    w.get_by_role("button", name="Cancel").click()
    assert page.study(study)["remarks"] == 1
    drop.click()
    w.get_by_role("button", name="Yes, delete it").click()
    w.get_by_role("button", name="Delete the run and its remarks").click()
    run.wait_for(state="detached")
    assert page.study(study)["remarks"] == 0 and w.trouble == []


def test_an_ai_version_in_the_history_and_on_a_phone(ready, window):  # noqa: F811
    page, study = ready
    page.ok("PUT", "mode", {"mode": "professional"})
    page.ok("PUT", f"studies/{study}", {"name": "W" * 80, "note": "n" * 300})
    handed_in(page, study, GET, decisions(("s2", "main", "reject", ["no_benefit"])), "Done.")
    audit_ended(page, study)
    remark(page, study, 1, "x" * 400, version=1, label="L" * 60)
    phone = window(page, f"#/history/{study}", width=390, locale="es-ES")
    version = phone.locator("#entry-1-1")
    version.get_by_text("Partes que quitó el segundo agente: 1").wait_for()
    version.get_by_text("Modelado por un sustituto").wait_for()
    assert not wide(phone)
    version.get_by_role("button", name="Añadir una observación").click()
    assert not wide(phone)
    version.get_by_role("button", name="Cancelar").click()
    version.get_by_role("link", name="Abrir tal como se entregó").click()
    phone.wait_for_url(re.compile(rf"#/study/{study}/1\.1h$"))
    phone.get_by_text("tal como se entregó, antes de que el segundo agente").wait_for()
    frame = phone.frame_locator("iframe")
    frame.locator("body[data-ready]").wait_for(timeout=60_000)
    assert phone.trouble == []
