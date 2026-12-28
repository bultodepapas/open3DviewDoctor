"""The agent as a modeller in the application: the switch, the second agent, and what the page and
the viewer get. Two programs play the two agents. Phantoms only."""

import json
import sys
from pathlib import Path

import pytest
from app_helpers import PASSWORD, Model, until

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modeler"))
from modeler_helpers import scene

from trasluz.app.auditor import EXCHANGE_FOLDER
from trasluz.app.store import AUDIT_TOOLS, MODEL_TOOLS
from trasluz.modeler import sandbox
from trasluz.modeler.merge import AgentModel
from trasluz.tools.admin import add_phantom

ASK = {"text": "Please join the pieces of the rod.", "language": "en", "audience": "clinician"}
SPACE = {"workspace_id": "<workspace_id>"}
REBUILD = [{"name": "rebuild"}, {"name": "restore_volume"}]


def add_scene(page):
    """A finished study with a block (s1), two balls (s2, s3), a broken rod (s4) and a tube (s5)."""
    store = page.app.store
    study = store.create("synthetic")
    store.set_up_workspace(study.id, add_phantom(store.folder(study.id), "scene", scene()))
    store.update(study.id, state="queued", queued="2026-01-01T00:00:00Z", files=1)
    page.app.worker.wake()
    assert page.wait(study.id, "complete", "failed")["state"] == "complete"
    return study.id


@pytest.fixture
def ready(start):
    """The scene, a stand-in allowed for it, and nothing switched on. There is no Blender: the
    operations used here need none."""
    page = start()
    study = add_scene(page)
    page.ok("PUT", "settings", {"kind": "standin", "model": "standin"})
    recipient = page.ok("GET", "settings")["provider"]["recipient"]
    page.ok("POST", f"studies/{study}/chat/consent", {"recipient": recipient})
    return page, study


def switch(page, study, on=True):
    return page.ok("POST", f"studies/{study}/modelling", {"on": on})["modelling"]


def step(ids, operations, **more):
    return ("model_apply", {**SPACE, "structure_ids": ids, "operations": operations, **more})


def opening():
    return [
        [("list_studies", {})],
        [("get_skills", {"modelling": "modeller"})],
        [("model_open", {"report_id": "<report_id>"})],
    ]


def decisions(*items):
    keys = ("structure_id", "part", "decision", "reasons")
    given = [dict(zip(keys, i, strict=False)) for i in items]
    return [("audit_decide", {**SPACE, "decisions": given})]


GET = [("audit_get", {"report_id": "<report_id>"})]


def events_after(page, study, n):
    """The events once ``n`` turns have ended."""
    chat = page.app.chats.get(study)
    until(lambda: [e["kind"] for e in chat.after(0, 0)].count("done") >= n, 60)
    return chat.after(0, 0)


def approve(page, study, events, approved=True):
    asked = [e for e in events if e["kind"] == "approval"][-1]
    path = f"studies/{study}/chat/approvals/{asked['approval_id']}"
    return page.ask("POST", path, {"approved": approved})


def audited(page, study):
    def ended():
        said = page.study(study)["modelling"]
        return said["audit"] and said["audit"]["state"] != "running" and said

    return until(ended, 60)


def tools_of(model):
    return {t["name"] for t in model.requests[0]["request"]["tools"]}


def test_the_modelling_tools_exist_only_where_a_person_switched_them_on(ready):
    page, study = ready
    said = page.study(study)["modelling"]
    assert said["possible"] and said["on"] is False and said["version"] is None
    before = Model(page.app.data / "standin", "One.")
    page.ok("POST", f"studies/{study}/chat", ASK)
    events_after(page, study, 1)
    assert not tools_of(before) & {*MODEL_TOOLS, *AUDIT_TOOLS}
    assert "modeller" not in json.dumps(before.requests[0]["request"]["messages"])

    assert switch(page, study)["on"] is True
    assert page.app.chats.get(study) is None  # its tools no longer hold
    after = Model(page.app.data / "standin", "One.", "Two.")
    page.ok("POST", f"studies/{study}/chat", ASK)
    events = events_after(page, study, 1)
    assert tools_of(after) >= set(MODEL_TOOLS) and not tools_of(after) & set(AUDIT_TOOLS)
    sent = after.requests[0]["request"]["messages"][-1]
    assert "modelling set to modeller" in json.dumps(sent)
    assert events[0]["text"] == ASK["text"]  # the page shows what the person wrote
    page.ok("POST", f"studies/{study}/chat", ASK)
    events_after(page, study, 2)
    last = json.dumps(after.requests[1]["request"]["messages"][-1])
    assert "modelling set to modeller" not in last

    assert switch(page, study, False)["on"] is False
    log = (page.app.data / "audit.jsonl").read_text()
    assert log.count('"modelling_switched"') == 2


def test_the_switch_needs_a_model_a_provider_and_a_plain_answer(start):
    page = start(worker=False)
    study = page.ok("POST", "studies/example")["id"]
    assert page.study(study)["modelling"]["possible"] is False
    address = f"studies/{study}/modelling"
    assert page.ask("POST", address, {"on": True})[0] == 409
    assert page.ask("POST", address, {"on": "yes"})[0] == 400
    assert page.ask("POST", f"studies/{study}/audit", {})[0] == 409


def test_a_whole_round_with_an_auditor_that_takes_one_part_away(ready):
    page, study = ready
    switch(page, study)
    modeller = Model(
        page.app.data / "standin",
        *opening(),
        [step(["s1", "s2", "s3"], REBUILD)],  # counts as measured
        [step(["s4"], [{"name": "bridge"}], part="bridge1", keep_modelled=True)],  # an estimate
        [step(["s1"], [{"name": "tube"}], keep_modelled=True)],  # contradicts the scan
        [("model_submit", SPACE)],
        "Handed in.",
    )
    auditor = Model(
        page.app.data / EXCHANGE_FOLDER,
        GET,
        decisions(("s1", "main", "no_objection"), ("s4", "bridge1", "no_objection")),
        decisions(("s2", "main", "reject", ["no_benefit"]), ("s3", "main", "no_objection")),
        "Done.",
    )
    page.ok("POST", f"studies/{study}/chat", ASK)
    events = events_after(page, study, 1)
    results = [e for e in events if e["kind"] == "tool_result"]
    assert [e["name"] for e in results if not e["ok"]] == [], results
    steps = json.dumps(modeller.requests[-1]["request"]["messages"])
    assert "The scripts rejected this change" in steps
    asked = next(e for e in events if e["kind"] == "approval")
    assert asked["tool"] == "model_submit"
    assert page.study(study)["modelling"]["version"] is None  # nothing before the person's yes
    assert "model-agent.glb" not in page.study(study)["downloads"]

    measured = page.raw("GET", f"/view/{study}/study/model.glb")[2]
    assert approve(page, study, events)[0] == 200
    events_after(page, study, 2)
    said = audited(page, study)
    assert said["audit"] == {"state": "done"}
    assert said["version"]["changed"] and said["version"]["audit"] == "lowered"
    assert said["version"]["audit_text"]["es"] and said["version"]["note"]["en"]
    assert tools_of(auditor) == set(AUDIT_TOOLS)
    asked_of_it = auditor.requests[-1]["request"]
    whole = json.dumps(asked_of_it)
    assert ASK["text"] not in whole and "Handed in." not in whole
    # Its own instructions, and not those of a conversation with a person.
    system = json.dumps(asked_of_it["system"])
    assert "Audit another agent" in system and "You are the second agent" in system
    assert "chat panel" not in system and "core-rules" not in system
    assert "[application]" not in json.dumps(asked_of_it["messages"])

    # What the viewer and the downloads get, and that the measured model is what it was.
    record = json.loads(page.raw("GET", f"/view/{study}/study/agent/agent-model.json")[2])
    shown = {s["key"]: s for s in record["structures"]}
    assert (shown["ball_left"]["shown"], shown["ball_right"]["shown"]) == ("measured", "agent")
    (bridge,) = shown["rod"]["parts"]
    assert bridge["modelled_by_ai"] and bridge["tier"] == "C" and bridge["node"] == "rod__bridge1"
    glb = page.raw("GET", f"/view/{study}/study/agent/model-agent.glb")[2]
    downloads = page.study(study)["downloads"]
    assert downloads["model-agent.glb"] == len(glb) and downloads["model.glb"] == len(measured)
    status, headers, data = page.raw("GET", f"/api/studies/{study}/download/model-agent.glb")
    assert (status, data) == (200, glb) and "model-agent.glb" in headers["Content-Disposition"]
    assert page.raw("GET", f"/view/{study}/study/model.glb")[2] == measured
    log = (page.app.data / "audit.jsonl").read_text()
    assert '"model_audit_started"' in log and '"model_audit_ended"' in log


def handed_in(page, study, *auditor):
    """A version with the first ball rebuilt, and what the second agent does about it."""
    switch(page, study)
    Model(
        page.app.data / "standin",
        *opening(),
        [step(["s2"], REBUILD)],
        [("model_submit", SPACE)],
        "Handed in.",
    )
    played = Model(page.app.data / EXCHANGE_FOLDER, *auditor)
    page.ok("POST", f"studies/{study}/chat", ASK)
    approve(page, study, events_after(page, study, 1))
    events_after(page, study, 2)
    return played


def test_an_audit_that_decides_nothing_is_not_called_an_audit(ready):
    page, study = ready
    handed_in(page, study, GET, "It all looks right to me.")
    said = audited(page, study)
    assert said["audit"] == {"state": "failed", "reason": "not_finished"}
    assert said["version"]["audit"] == "not_audited"
    # A person can have it done again.
    Model(page.app.data / EXCHANGE_FOLDER, GET, decisions(("s2", "main", "no_objection")), "Done.")
    assert page.ok("POST", f"studies/{study}/audit", {})["modelling"]["audit"]["state"] == "running"
    said = audited(page, study)
    assert said["audit"] == {"state": "done"} and said["version"]["audit"] == "no_objection"


def test_the_auditor_is_reminded_of_parts_it_left_out(ready):
    page, study = ready
    switch(page, study)
    Model(
        page.app.data / "standin",
        *opening(),
        [step(["s2", "s3"], REBUILD)],
        [("model_submit", SPACE)],
        "Handed in.",
    )
    auditor = Model(
        page.app.data / EXCHANGE_FOLDER,
        GET,
        decisions(("s2", "main", "no_objection")),
        "Done.",
        decisions(("s3", "main", "care", ["close_to_limit"])),
        "Done.",
    )
    page.ok("POST", f"studies/{study}/chat", ASK)
    approve(page, study, events_after(page, study, 1))
    assert audited(page, study)["version"]["audit"] == "lowered"
    assert "no decision yet: s3 main" in json.dumps(auditor.requests[3]["request"]["messages"][-1])


def test_a_new_version_waits_until_the_audit_of_the_last_one_ended(ready):
    page, study = ready
    model = handed_in(page, study)  # an auditor that does not answer
    assert model.requests == []
    assert page.study(study)["modelling"]["audit"] == {"state": "running"}
    Model(page.app.data / "standin", [("model_submit", SPACE)], "Handed in again.")
    page.ok("POST", f"studies/{study}/chat", ASK)
    events = events_after(page, study, 3)
    assert approve(page, study, events) == (409, {"error": "audit_running"})
    assert page.ask("POST", f"studies/{study}/audit", {}) == (409, {"error": "audit_running"})
    # Switching off ends the audit at once, and says so.
    said = switch(page, study, False)
    assert said["audit"] == {"state": "failed", "reason": "stopped"}
    assert said["version"]["audit"] == "not_audited"


@pytest.mark.skipif(sandbox.contained(), reason="this machine has the sandbox")
def test_a_script_is_shown_to_the_person_and_refused_without_a_sandbox(ready):
    page, study = ready
    assert switch(page, study)["scripts"] is False
    code = "import workshop\nprint('to be read')"
    Model(
        page.app.data / "standin",
        *opening(),
        [("model_script", {**SPACE, "structure_ids": ["s1"], "code": code})],
        "It cannot run here.",
    )
    page.ok("POST", f"studies/{study}/chat", ASK)
    events = events_after(page, study, 1)
    asked = next(e for e in events if e["kind"] == "approval")
    assert asked["tool"] == "model_script" and asked["arguments"]["code"] == code
    approve(page, study, events)
    refused = [e for e in events_after(page, study, 2) if e["kind"] == "tool_result"][-1]
    assert not refused["ok"] and refused["code"] == "no_sandbox"
    assert refused["text"]["en"] and refused["text"]["es"]


def test_a_damaged_version_is_not_offered(ready):
    page, study = ready
    handed_in(page, study, GET, decisions(("s2", "main", "no_objection")), "Done.")
    audited(page, study)
    (folder,) = page.app.store.folder(study).glob("private/runs/*/out/agent")
    assert AgentModel.load(folder).changed
    with (folder / "model-agent.glb").open("ab") as f:
        f.write(b"\0")
    (folder / "agent-model.json").touch()
    assert page.study(study)["modelling"]["version"] is None
    manifest = json.loads(page.raw("GET", f"/view/{study}/study/manifest.json")[2])
    assert manifest["withheld"] == ["agent"]
    assert not [n for n in manifest["files"] if n.startswith("agent/")]


def test_an_illustration_is_in_a_file_of_its_own_and_goes_when_the_auditor_rejects_it(ready):
    page, study = ready
    switch(page, study)
    Model(
        page.app.data / "standin",
        *opening(),
        [step(["s2"], REBUILD)],
        [step(["s5"], [{"name": "ghost"}], part="ghost1", keep_modelled=True)],
        [("model_submit", SPACE)],
        "Handed in.",
    )
    page.ok("POST", f"studies/{study}/chat", ASK)
    approve(page, study, events_after(page, study, 1))
    events_after(page, study, 2)
    name = "model-agent-illustrations.glb"

    def served():
        files = json.loads(page.raw("GET", f"/view/{study}/study/manifest.json")[2])["files"]
        record = json.loads(page.raw("GET", f"/view/{study}/study/agent/agent-model.json")[2])
        return files, record, page.study(study)

    files, record, said = served()
    (ghost,) = next(s for s in record["structures"] if s["key"] == "tube")["parts"]
    assert ghost["file"] == name and ghost["node"] == "tube__ghost1"
    main = page.raw("GET", f"/view/{study}/study/agent/model-agent.glb")[2]
    drawn = page.raw("GET", f"/view/{study}/study/agent/{name}")[2]
    assert b"tube__ghost1" in drawn and b"tube__ghost1" not in main
    assert files[f"agent/{name}"] == said["downloads"][name] == len(drawn)
    assert page.raw("GET", f"/api/studies/{study}/download/{name}")[2] == drawn

    decided = decisions(("s2", "main", "no_objection"), ("s5", "ghost1", "reject", ["no_benefit"]))
    Model(page.app.data / EXCHANGE_FOLDER, GET, decided, "Done.")
    audited(page, study)
    files, record, after = served()
    assert record["illustrations"] is None and f"agent/{name}" not in files
    assert name not in after["downloads"] and "model-agent.glb" in after["downloads"]
    assert page.raw("GET", f"/view/{study}/study/agent/{name}")[0] == 404
    # The page hears of it although the main file holds the same shapes.
    assert after["modelling"]["version"]["id"] != said["modelling"]["version"]["id"]


def test_a_missing_illustration_withholds_the_version(ready):
    page, study = ready
    switch(page, study)
    Model(
        page.app.data / "standin",
        *opening(),
        [step(["s5"], [{"name": "ghost"}], part="ghost1", keep_modelled=True)],
        [("model_submit", SPACE)],
        "Handed in.",
    )
    Model(
        page.app.data / EXCHANGE_FOLDER,
        GET,
        decisions(("s5", "ghost1", "no_objection")),
        "Done.",
    )
    page.ok("POST", f"studies/{study}/chat", ASK)
    approve(page, study, events_after(page, study, 1))
    assert audited(page, study)["version"]["changed"]
    (folder,) = page.app.store.folder(study).glob("private/runs/*/out/agent")
    (folder / "model-agent-illustrations.glb").unlink()
    (folder / "agent-model.json").touch()
    assert page.study(study)["modelling"]["version"] is None


def test_the_viewer_says_your_scan_only_of_a_persons_own(ready):
    page, study = ready
    address = f"/view/{study}/study/explanation-patient.json"
    before = page.raw("GET", address)[2].decode()
    phrases = page.raw("GET", f"/view/{study}/phrases.json")[2].decode()
    assert "your scan" not in before + phrases and "su estudio" not in before + phrases
    assert "this test object" in before
    page.app.store.update(study, kind="personal")
    own = page.raw("GET", address)[2].decode()
    assert "your scan" in own
    (raw,) = page.app.store.folder(study).glob("private/runs/*/out/explanation-patient.json")
    assert json.loads(own) == json.loads(raw.read_text())


def test_a_person_switches_it_on_approves_and_sees_what_is_modelled(ready, chrome):
    page, study = ready
    page.ok("PUT", "mode", {"mode": "patient"})
    Model(
        page.app.data / "standin",
        *opening(),
        [step(["s2", "s3"], REBUILD)],
        [step(["s4"], [{"name": "bridge"}], part="bridge1", keep_modelled=True)],
        [step(["s5"], [{"name": "ghost"}], part="ghost1", keep_modelled=True)],
        [("model_script", {**SPACE, "structure_ids": ["s1"], "code": "print('to be read')"})],
        [("model_submit", SPACE)],
        "Handed in.",
    )
    context = chrome.new_context(viewport={"width": 1600, "height": 950}, locale="en-US")
    window = context.new_page()
    trouble = []
    window.on("pageerror", lambda e: trouble.append(str(e)))
    window.on("console", lambda m: trouble.append(m.text) if m.type == "error" else None)
    window.goto(page.app.url)
    window.get_by_label("Password").fill(PASSWORD)
    window.get_by_role("button", name="Log in").click()
    window.goto(f"{page.app.url}#/study/{study}")
    window.get_by_role("button", name="I have read this").click()
    viewer = window.frame_locator("iframe")
    viewer.locator("body[data-ready]").wait_for(timeout=60_000)
    assert viewer.locator("#version").is_hidden()

    window.locator("#review-toggle").click()
    window.get_by_text("AI work on the model: off").click()
    window.get_by_text("not a way to a more accurate model").wait_for()
    window.get_by_label("Let the AI agent work").check()
    window.get_by_text("AI work on the model: on").wait_for()
    window.get_by_text("cannot run on this machine").first.wait_for()
    window.get_by_text("AI work on the model: on").click()  # folded again
    window.get_by_role("button", name="Ask").click()
    window.get_by_label("Your question").fill("Please join the pieces of the rod.")
    window.get_by_role("button", name="Send").click()

    script = window.locator(".approval", has_text="May this script of the AI run?")
    script.get_by_text("print('to be read')").wait_for(timeout=60_000)
    script.get_by_text("Works on: Block").wait_for()
    script.get_by_role("button", name="Approve").click()
    window.locator(".log").get_by_text("a closed place to run a script is missing").first.wait_for()
    hand_in = window.locator(".approval", has_text="May this version be handed in?")
    hand_in.get_by_role("button", name="Approve").click(timeout=60_000)
    window.get_by_text("Checking AI version").wait_for()

    # The measured model is still the one that is shown.
    viewer.locator("#version").wait_for()
    assert viewer.get_by_role("radio", name="Measured model").is_checked()
    assert viewer.get_by_text("Modelled by the AI").count() == 0
    viewer.locator("label", has_text="AI version").click()
    note = viewer.locator("#version-note")
    note.get_by_text("This is a version of the model that an AI worked on.").wait_for()
    note.get_by_text("No second agent has checked this version.").wait_for()
    window.locator("#representation option[value='ai:1:1']:checked").wait_for(state="attached")
    window.locator("#representation").select_option("run:1")
    window.locator("#representation option[value='run:1']:checked").wait_for(state="attached")
    viewer.locator("label", has_text="AI version").click()
    note.get_by_text("No second agent has checked this version.").wait_for()
    note.get_by_text("modelled by the AI, not measured").wait_for()
    viewer.locator("#toggle-list").click()
    bridge = viewer.get_by_role("row", name="Rod: added joining piece")
    bridge.get_by_text("Modelled by the AI").wait_for()
    ghost = viewer.get_by_role("row", name="Tube: added continuation")
    ghost.get_by_text("Illustration by the AI").wait_for()
    assert ghost.locator("[data-state]").count() == 0  # nothing in the scan speaks for it
    assert ghost.get_by_role("checkbox").get_attribute("aria-checked") == "false"
    inside = window.frames[1]
    tiers = "() => [...viewer.scene.structures].map(([k, s]) => [k, s.facts.tier, s.visible])"
    drawn = {k: (tier, seen) for k, tier, seen in inside.evaluate(tiers)}
    assert drawn["rod__bridge1"] == ("C", True) and drawn["tube__ghost1"] == ("D", False)
    bridge.click()
    panel = viewer.locator("#detail")
    panel.get_by_text("this shape is an estimate that no slice of the scan contradicts").wait_for()
    panel.get_by_text("This piece joins two measured pieces across a gap.").wait_for()
    assert panel.get_by_text("cm³").count() == 0
    viewer.locator("label:has(input[value=clinician])").click()
    viewer.get_by_role("row", name="ball", exact=False).first.click()
    panel.locator(".facts").get_by_text("cm³").first.wait_for()  # from the report
    panel.get_by_text("The text below is about the measured model.").wait_for()
    viewer.get_by_role("button", name="Show all").click()
    assert dict(inside.evaluate(tiers.replace("s.facts.tier, ", "")))["tube__ghost1"] is False
    ghost.get_by_role("checkbox").click()
    assert dict(inside.evaluate(tiers.replace("s.facts.tier, ", "")))["tube__ghost1"] is True

    # The auditor takes the joining piece away: the viewer hears of it by itself.
    Model(
        page.app.data / EXCHANGE_FOLDER,
        GET,
        decisions(
            ("s2", "main", "no_objection"),
            ("s3", "main", "no_objection"),
            ("s4", "bridge1", "reject", ["too_much_modelled"]),
            ("s5", "ghost1", "no_objection"),
        ),
        "Done.",
    )
    note.get_by_text("It rejected some changes or asked for care").wait_for(timeout=60_000)
    bridge.wait_for(state="detached")
    viewer.get_by_role("row", name="Rod", exact=False).click()
    panel.get_by_text("A change by the AI that is not used").wait_for()
    window.get_by_text("Checking AI version").wait_for(state="hidden")
    window.locator("#review-toggle").click()
    window.get_by_text("The pictures and the video show the measured model").first.wait_for()

    window.locator("label[lang=es]").click()
    note.get_by_text("Esta es una versión del modelo en la que trabajó una IA").wait_for()
    viewer.locator("label", has_text="Modelo medido").click()
    note.wait_for(state="hidden")
    assert ("rod__bridge1" in str(inside.evaluate(tiers))) is False
    window.get_by_role("tab", name="Archivos").click()
    window.get_by_text("Versión de la IA del modelo 3D").wait_for()
    window.get_by_text("Modelo 3D medido (GLB)").wait_for()
    context.close()
    assert trouble == []
