"""An exam that is processed more than once: nothing is lost, each run says how it was made, and
two of them, or two versions of agents, can be compared. Phantoms and invented values only."""

import json
import threading
import time

import pytest
from app_helpers import KEY, PASSWORD, Model, fake_blender, stop, until
from test_app_modelling import (
    ASK,
    GET,
    REBUILD,
    SPACE,
    add_scene,
    approve,
    audited,
    decisions,
    events_after,
    handed_in,
    opening,
    step,
)

from trasluz.app.auditor import EXCHANGE_FOLDER
from trasluz.app.uploads import KEEP_FREE_BYTES

ENDED = ("complete", "stopped", "refused", "failed", "cancelled")


def wait_run(page, study, run, *states):
    path = f"studies/{study}/runs/{run}"
    return until(lambda: (s := page.ok("GET", path))["state"] in (states or ENDED) and s, 90)


def again(page, study, **more):
    run = page.ok("POST", f"studies/{study}/again", more)["run"]
    return wait_run(page, study, run)


def example(page):
    study = page.ok("POST", "studies/example")["id"]
    assert page.wait(study, *ENDED)["state"] == "complete"
    return study


def everything(page, study, run):
    """What a person can get of a run."""
    base = f"studies/{study}/runs/{run}"
    names = page.ok("GET", base)["downloads"]
    return (
        page.ok("GET", f"{base}/report"),
        page.ok("GET", f"{base}/pictures"),
        {n: page.raw("GET", f"/api/{base}/download/{n}")[2] for n in names if n != "pictures.zip"},
        page.raw("GET", f"/view/{study}/{run}/study/manifest.json")[2],
    )


# -- run again ----------------------------------------------------------------------------------------


def test_a_new_run_leaves_the_earlier_one_as_it_was(start, tmp_path, monkeypatch):
    monkeypatch.setenv("TRASLUZ_BLENDER", str(fake_blender(tmp_path)))
    page = start()
    study = example(page)
    until(lambda: page.study(study)["pictures"]["state"] == "made")
    before = everything(page, study, 1)
    assert before[1]["orders"] and before[2]["model.glb"][:4] == b"glTF"

    made = page.ok("POST", f"studies/{study}/again", {})
    assert (made["run"], made["state"]) == (2, "queued")
    # While the second one is on its way the exam still shows the first.
    said = page.study(study)
    assert (said["run"], said["state"], said["runs"][0]["run"]) == (1, "complete", 2)
    assert page.ask("POST", f"studies/{study}/again", {}) == (409, {"error": "wrong_state"})

    second = wait_run(page, study, 2)
    assert second["state"] == "complete", second
    assert everything(page, study, 1) == before
    assert page.study(study)["run"] == 2  # the newest complete one
    listed = page.ok("GET", f"studies/{study}/runs")
    assert [r["run"] for r in listed["runs"]] == [2, 1] and listed["shown"] == 2
    assert all(r["bytes"] > 10_000 for r in listed["runs"])

    stop(page.app)
    page = start()
    assert everything(page, study, 1) == before and page.study(study)["run"] == 2


def test_a_person_chooses_which_run_is_shown(start):
    page = start()
    study = example(page)
    again(page, study)
    assert page.ok("PUT", f"studies/{study}", {"shown": 1})["run"] == 1
    assert page.study(study)["run"] == page.ok("GET", "studies")["studies"][0]["run"] == 1
    for wrong, status in ((7, 404), ("1", 400), (True, 400)):
        assert page.ask("PUT", f"studies/{study}", {"shown": wrong})[0] == status
    # The choice was among the runs there were. A new one is shown when it is ready.
    again(page, study)
    assert page.study(study)["run"] == 3
    assert page.ask("GET", f"studies/{study}/runs/9")[0] == 404
    assert page.raw("GET", f"/view/{study}/9/study/manifest.json")[0] == 404


def test_one_run_can_be_deleted_and_never_the_last(start):
    page = start()
    study = example(page)
    folder = page.app.store.folder(study)
    assert page.ask("DELETE", f"studies/{study}/runs/1") == (409, {"error": "last_run"})
    again(page, study)
    page.ok("GET", f"studies/{study}/comparison?a=1&b=2")
    assert list((folder / "comparisons").glob("*.json"))
    until(lambda: not page.app.worker.busy_with(study))
    left = page.ok("DELETE", f"studies/{study}/runs/1")
    assert [r["run"] for r in left["runs"]] == [2] and left["run"] == 2
    assert not (folder / "private").exists() and not (folder / "comparisons").exists()
    assert (folder / "runs/2/private").is_dir()
    assert page.ask("GET", f"studies/{study}/runs/1/report")[0] == 404
    # What a service that ended in the middle of it would leave goes at the next start.
    for name in ("private", "runs/7"):
        (folder / name).mkdir()
    page.app.store.clean_up()
    assert not (folder / "private").exists() and not (folder / "runs/7").exists()
    # The input is still there, and a number is not used twice.
    third = again(page, study)
    assert (third["run"], third["state"]) == (3, "complete")
    page.ok("DELETE", f"studies/{study}/runs/3")
    assert page.ok("POST", f"studies/{study}/again", {})["run"] == 4
    assert wait_run(page, study, 4)["state"] == "complete"
    until(lambda: not page.app.worker.busy_with(study))
    page.ok("DELETE", f"studies/{study}")
    assert not folder.exists()


def test_a_failed_run_does_not_hide_the_one_before(start):
    page = start(worker=False)
    store = page.app.store
    study = page.ok("POST", "studies/example")["id"]
    store.update(study, 1, state="complete", result={"has_3d_model": True}, run="r")
    page.ok("POST", f"studies/{study}/again", {})
    page.ok("POST", f"studies/{study}/runs/2/cancel")
    assert [r["state"] for r in page.study(study)["runs"]] == ["cancelled", "complete"]
    assert page.study(study)["run"] == 1
    assert page.ok("POST", f"studies/{study}/again", {})["run"] == 3
    # A service that lost its power: that run failed, the others are what they were.
    store.update(study, 3, state="running")
    stop(page.app)
    page = start(worker=False)
    said = page.study(study)
    assert [r["state"] for r in said["runs"]] == ["failed", "cancelled", "complete"]
    assert said["run"] == 1
    page.app.uploads._free_bytes = lambda _: KEEP_FREE_BYTES - 1
    assert page.ask("POST", f"studies/{study}/again", {}) == (409, {"error": "disk_full"})


def test_a_record_from_before_there_were_runs_is_one_run(start):
    """As the installations before this change left them: one flat record, no ``making``."""
    page = start()
    study = example(page)
    (out,) = page.app.store.folder(study).glob("private/runs/*/out")
    report = page.ok("GET", f"studies/{study}/report")
    stop(page.app)
    path = page.app.store.folder(study) / "study.json"
    new = json.loads(path.read_text())
    (run,) = new.pop("runs")
    for name in ("shown", "last_run", "consents"):
        new.pop(name)
    run.pop("run_number")
    path.write_text(json.dumps(new | run | {"consent": "standin (this machine)", "name": "Block"}))
    ended = json.loads((out / "run.json").read_text())
    ended.pop("making")
    (out / "run.json").write_text(json.dumps(ended))
    (out / "run.json.sha256").unlink()

    page = start()
    said = page.study(study)
    assert (said["run"], said["name"], said["state"]) == (1, "Block", "complete")
    assert page.ok("GET", f"studies/{study}/report") == report
    page.ok("PUT", "settings", {"kind": "standin", "model": "standin"})
    assert page.ok("GET", f"studies/{study}/chat")["state"] == "ready"  # the consent holds
    made = page.ok("GET", f"studies/{study}/making")["making"]
    assert made["recorded"] is False and made["record"] is None and made["machine"] is None
    assert made["program"]["version"] and made["seconds"] > 0 and made["series"]["slices"]
    assert again(page, study)["state"] == "complete"
    found = page.ok("GET", f"studies/{study}/comparison?a=1&b=2")
    assert found["how_made"]["taken_from"] == "report"
    assert all(s["surfaces"]["identical"] for s in found["structures"])


# -- how it was made --------------------------------------------------------------------------------------


def test_a_run_says_how_it_was_made(start):
    page = start()
    study = example(page)
    made = page.ok("GET", f"studies/{study}/runs/1/making")["making"]
    assert made["recorded"] and made["record"]["run_id"]
    assert made["segmentation"]["by_model"] is False  # the labels came with the phantom
    # The phantom has one series and no spine for a spine model to look at.
    assert made["segmentation"]["spine_model"] is None and made["other_series_used"] == 0
    assert made["refined"] in (True, False)
    assert made["machine"]["cores"] and made["seconds"] > 0 and made["filled"] in (True, False)
    assert set(made["series"]) >= {"modality", "slices", "orientation"}
    assert str(page.app.data) not in json.dumps(made)
    (listed,) = page.ok("GET", f"studies/{study}/runs")["runs"]
    assert "record" not in listed["making"] and listed["making"]["agent_versions"] == []


# -- comparing ----------------------------------------------------------------------------------------------


def test_two_runs_are_compared_once_and_kept(start, monkeypatch):
    page = start()
    study = example(page)
    again(page, study)
    address = f"studies/{study}/comparison"
    found = page.ok("GET", f"{address}?a=1&b=2")
    assert found["a"] == {"run": 1, "version": None} and found["same_label_map"]
    assert found["how_made"]["same_recipe"] and found["agents"] is None
    assert len(found["structures"]) == 4
    one = found["structures"][0]
    assert one["name"]["es"] and one["a"]["state"]["text"]["en"] and one["surfaces"]["identical"]
    assert one["volume_difference_mm3"] == 0
    with monkeypatch.context() as m:
        m.setattr(page.app.comparisons, "_measure", None)  # it is not measured again
        assert page.ok("GET", f"{address}?a=1&b=2") == found
    refused = {"a=1&b=1": "same_twice", "a=1&b=x": "malformed", "a=1": "malformed"}
    for query, code in refused.items():
        assert page.ask("GET", f"{address}?{query}") == (409, {"error": code})
    assert page.ask("GET", f"{address}?a=1&b=3")[0] == 404
    assert page.ask("GET", f"{address}?a=1&b=1.1")[0] == 404


@pytest.fixture
def ready(start):
    page = start()
    study = add_scene(page)
    page.ok("PUT", "settings", {"kind": "standin", "model": "standin"})
    page.ok("POST", f"studies/{study}/chat/consent", {"recipient": "standin (this machine)"})
    return page, study


def second_version(page, study):
    """Another agent on the same run, that works on the other ball."""
    page.ok("DELETE", f"studies/{study}/chat")
    Model(
        page.app.data / "standin",
        *opening(),
        [step(["s3"], REBUILD)],
        [("model_submit", SPACE)],
        "Handed in.",
    )
    Model(page.app.data / EXCHANGE_FOLDER, GET, decisions(("s3", "main", "no_objection")), "Done.")
    page.ok("POST", f"studies/{study}/chat", ASK)
    approve(page, study, events_after(page, study, 1))
    events_after(page, study, 2)
    return audited(page, study)


def test_every_version_of_an_agent_can_be_seen_and_compared(ready):
    page, study = ready
    handed_in(page, study, GET, decisions(("s2", "main", "no_objection")), "Done.")
    audited(page, study)
    second_version(page, study)
    newest, first = page.ok("GET", f"studies/{study}/runs/1/making")["making"]["agent_versions"]
    assert (newest["version"], first["version"]) == (2, 1)
    assert first["modellers"] == first["auditors"] == [{"provider": "standin", "model": "standin"}]
    assert first["steps"] >= 1 and first["audit"] == "no_objection" and first["counts"]["measured"]

    def shown(pick):
        record = page.raw("GET", f"/view/{study}/{pick}/study/agent/agent-model.json")[2]
        return {s["key"]: s["shown"] for s in json.loads(record)["structures"]}

    assert (shown("1.1")["ball_left"], shown("1.2")["ball_left"]) == ("agent", "measured")
    assert shown("1") == shown("1.2")
    one, two = (
        page.raw("GET", f"/view/{study}/{p}/study/agent/model-agent.glb")[2] for p in ("1.1", "1.2")
    )
    assert one[:4] == two[:4] == b"glTF" and one != two
    assert page.raw("GET", f"/view/{study}/1.3/study/manifest.json")[0] == 404

    address = f"studies/{study}/comparison"
    parts = page.ok("GET", f"{address}?a=1.1&b=1.2")["agents"]["parts"]
    assert {(p["a"], p["b"]) for p in parts} == {(None, "measured"), ("measured", None)}
    assert all(p["between"]["max_mm"] > 0 for p in parts)
    (own,) = [p for p in page.ok("GET", f"{address}?a=1&b=1.1")["agents"]["parts"] if p["b"]]
    assert own["from_measured"]["b"]["p95_mm"] > 0
    # The same for one structure on the images: where the two are farthest apart.
    asked = f"/view/{study}/1/study/changes.json"
    code, _, answer = page.raw("GET", f"{asked}?key=ball_left&beside=1.1")
    places = json.loads(answer)["places"]
    assert code == 200 and places[0]["mm"] == pytest.approx(own["from_measured"]["b"]["max_mm"], abs=0.02)
    # Without a second one in the address it is the newest version, whose ball is the measured one.
    code, _, answer = page.raw("GET", f"{asked}?key=ball_left")
    assert code == 200 and json.loads(answer)["places"] == []
    assert page.raw("GET", f"{asked}?key=ball_left&beside=7")[0] == 404
    assert page.raw("GET", f"{asked}?key=..%2Fmodel&beside=1.1")[0] == 404
    assert page.raw("GET", f"{asked}?key=ball_left", headers={"Cookie": None})[0] in (302, 303, 401)
    assert page.raw("GET", f"/view/{study}/1.1/study/changes.json?key=ball_left&beside=1.1")[0] == 409
    assert page.ok("GET", f"studies/{study}")["modelling"]["version"]["changed"]


def test_agents_work_on_the_run_they_were_asked_about(ready):
    page, study = ready
    handed_in(page, study, GET, decisions(("s2", "main", "no_objection")), "Done.")
    audited(page, study)
    chat = page.app.chats.get(study, 1)
    assert again(page, study)["state"] == "complete"
    second = page.study(study)
    assert second["run"] == 2 and second["modelling"]["version"] is None
    assert second["modelling"]["on"] is False  # a person switches it on for each run
    # The conversation about the first run is still there, and the second has none.
    assert page.app.chats.get(study, 1) is chat and page.app.chats.get(study) is None
    assert page.ok("GET", f"studies/{study}/runs/1")["modelling"]["version"]["changed"]
    assert page.ok("GET", f"studies/{study}/chat")["state"] == "ready"  # the consent is the exam's
    refused = page.ask("GET", f"studies/{study}/comparison?a=2&b=1.1")
    assert refused == (409, {"error": "compare_like_with_like"})
    assert page.raw("GET", f"/view/{study}/2/study/changes.json?key=ball_left&beside=1.1")[0] == 409
    until(lambda: not page.app.worker.busy_with(study))
    page.ok("DELETE", f"studies/{study}/runs/1")
    assert chat.closed


# -- more than one language model ------------------------------------------------------------------------------


def test_several_models_are_set_up_and_one_is_in_use(start):
    page = start(worker=False)
    page.ok("PUT", "settings", {"kind": "anthropic", "model": "claude-opus-5-6", "api_key": KEY})
    page.ok("PUT", "settings", {"kind": "anthropic", "model": "claude-sonnet-5-6"})
    said = page.ok("PUT", "settings", {"kind": "standin", "model": "standin"})
    assert [p["model"] for p in said["providers"]] == [
        "standin",
        "claude-sonnet-5-6",
        "claude-opus-5-6",
    ]
    assert KEY not in json.dumps(said)
    opus = said["providers"][2]["id"]
    said = page.ok("POST", f"settings/{opus}/use", {})
    assert said["provider"]["id"] == opus and page.app.settings.provider["api_key"] == KEY
    stop(page.app)
    page = start(worker=False)
    assert page.app.settings.provider["model"] == "claude-opus-5-6"
    # What goes is not replaced: another receiver is a person's choice.
    left = page.ok("DELETE", f"settings/{opus}")
    assert left["provider"] is None and len(left["providers"]) == 2
    page.ok("DELETE", f"settings/{left['providers'][1]['id']}")
    for p in page.ok("GET", "settings")["providers"]:
        page.ok("DELETE", f"settings/{p['id']}")
    assert KEY not in (page.app.data / "settings.json").read_text()
    assert page.ask("POST", f"settings/{opus}/use", {}) == (422, {"error": "unknown_provider"})


def test_a_consent_is_for_one_receiver_and_stays(start):
    page = start()
    study = example(page)
    page.ok("PUT", "settings", {"kind": "anthropic", "model": "claude-opus-5-6", "api_key": KEY})
    page.ok("PUT", "settings", {"kind": "standin", "model": "standin"})
    page.ok("POST", f"studies/{study}/chat/consent", {"recipient": "standin (this machine)"})
    chat = page.ok("GET", f"studies/{study}/chat")
    assert chat["state"] == "ready"
    page.ok("POST", f"settings/{chat['providers'][1]['id']}/use", {})
    assert page.ok("GET", f"studies/{study}/chat")["state"] == "consent_needed"
    page.ok("POST", f"settings/{chat['providers'][0]['id']}/use", {})
    assert page.ok("GET", f"studies/{study}/chat")["state"] == "ready"


# -- the pages ----------------------------------------------------------------------------------------------------


@pytest.fixture
def window(chrome):
    """A browser with a session, and what went wrong in it."""
    opened = []

    def window(page, address="", *, width=1280, locale="en-US"):
        context = chrome.new_context(viewport={"width": width, "height": 900}, locale=locale)
        opened.append(context)
        w = context.new_page()
        w.trouble = []
        w.on("pageerror", lambda e: w.trouble.append(str(e)))
        w.add_init_script("localStorage.setItem('app.notice', 'read')")
        w.goto(page.app.url)
        w.locator("input[type=password]").fill(PASSWORD)
        w.locator("button.main").click()
        w.locator("nav").wait_for()
        w.goto(f"{page.app.url}{address}")
        return w

    yield window
    for context in opened:
        context.close()


def wide(w):
    return w.evaluate(
        "document.documentElement.scrollWidth > innerWidth || document.getElementById('main').scrollWidth > document.getElementById('main').clientWidth"
    )


def test_processing_again_on_the_page(start, window, monkeypatch):
    page = start()
    page.ok("PUT", "mode", {"mode": "patient"})
    study = example(page)
    w = window(page, f"#/study/{study}")
    w.get_by_role("tab", name="Details and files").click()
    first = w.locator("#run-1")
    first.get_by_text("Made with version").wait_for()
    first.get_by_text("The outlines came with the test object").wait_for()
    first.get_by_text("The full record").click()
    first.get_by_text("recipe_sha256").wait_for()
    assert w.get_by_role("button", name="Delete this run").count() == 0  # the only one
    # The second run is held before it begins, so that the page can be seen while it waits.
    go_on, build = threading.Event(), page.app.worker._build
    monkeypatch.setattr(page.app.worker, "_build", lambda s: go_on.wait(60) and build(s))
    w.get_by_role("button", name="Process again").click()
    w.locator("dialog").get_by_text("Everything there is stays").wait_for()
    w.get_by_role("button", name="Yes, run it").click()
    w.wait_for_url(f"**/#/study/{study}/2")
    w.get_by_text("The runs before this one stay as they are.").wait_for()
    # From the first run one hears of the second.
    w.locator("#run").select_option("1")
    other = w.locator("#other-run")
    other.get_by_text("Run 2: Waiting").wait_for()
    go_on.set()
    other.get_by_text("Run 2: Ready").wait_for(timeout=60_000)
    assert w.locator("#run").input_value() == "1"  # it does not jump
    other.get_by_role("link", name="Go to Run 2").click()
    # The page is drawn again after the click: wait for the new choice, not for any.
    w.locator("#run option[value='2']:checked").wait_for(state="attached")
    assert w.locator("#run").input_value() == "2"
    w.locator("#run-2").wait_for()
    until(lambda: not page.app.worker.busy_with(study))
    w.locator("#run-1").get_by_role("button", name="Delete this run").click()
    w.get_by_role("button", name="Yes, delete it").click()
    w.locator("#run-1").wait_for(state="detached")
    assert w.locator("#run").count() == 0 and w.trouble == []


def test_the_comparison_on_the_page(start, window):
    page = start()
    page.ok("PUT", "mode", {"mode": "professional"})
    study = example(page)
    again(page, study)
    w = window(page, f"#/study/{study}")
    w.get_by_role("tab", name="Runs").click()
    w.get_by_role("link", name="Compare").click()
    table = w.locator("#structures-table")
    table.wait_for(timeout=60_000)
    assert table.locator("tbody tr").count() == 4
    table.get_by_text("the same surface").first.wait_for()
    w.get_by_text("Neither one is the truth").wait_for()
    w.locator("#compare-sort").select_option("name")
    names = table.locator("tbody th").all_inner_texts()
    assert names == sorted(names, key=str.lower)
    w.get_by_role("button", name="side by side").click()
    for n in range(2):
        frame = w.frame_locator("iframe").nth(n)
        frame.locator("body[data-ready]").wait_for(timeout=60_000)
    link = w.get_by_role("link", name="Both outlines on the images")
    address = w.evaluate("(e) => e.href", link.element_handle())
    both = window(page, address.removeprefix(page.app.url))
    both.wait_for_function("() => window.viewer?.versions?.surfaces", timeout=60_000)
    assert both.locator("#compare").is_checked()
    legend = both.locator("#two-legend").inner_text()
    assert "Run 1" in legend and "Run 2" in legend
    both.locator("[data-id=marker_right]").click()
    both.locator("#change-largest").click()
    both.get_by_text("the surface is the same in both versions").wait_for(timeout=60_000)
    assert both.trouble == []
    w.locator("#pick-b").select_option("1")
    w.get_by_text("Choose two different ones.").wait_for()
    assert w.trouble == []
    phone = window(page, f"#/compare/{study}/1/2", width=390, locale="es-ES")
    phone.get_by_text("Ninguno es la verdad").wait_for(timeout=60_000)
    assert not wide(phone)
    phone.goto(f"{page.app.url}#/study/{study}/1")
    phone.locator("#run").wait_for()
    phone.get_by_role("tab", name="Procesamientos").click()
    phone.locator("#run-1").wait_for()
    assert not wide(phone) and phone.trouble == []


def test_a_complete_run_without_a_structure_says_so(start, window):
    """The study is real, its result is put there: no phantom gives a complete run with nothing."""
    page = start()
    page.ok("PUT", "mode", {"mode": "patient"})
    study = example(page)
    result = page.app.store.get(study).result
    nothing = {"has_3d_model": False, "counts": result["counts"][:1], "warnings": []}
    page.app.store.update(study, result=result | nothing)
    w = window(page)
    w.locator("#studies").get_by_text("Nothing to model").wait_for()
    w.goto(f"{page.app.url}#/study/{study}")
    card = w.locator("#nothing")
    card.get_by_text("Nothing was found that this version can model").wait_for()
    card.get_by_text("nothing about the body").wait_for()
    assert w.get_by_text("Ready", exact=True).count() == 0 and w.trouble == []


def test_an_approval_waits_for_the_audit_and_goes_out_by_itself(ready, window):
    page, study = ready
    page.ok("PUT", "mode", {"mode": "patient"})
    handed_in(page, study)  # an auditor that does not answer yet
    Model(page.app.data / "standin", [("model_submit", SPACE)], "Handed in again.")
    page.ok("POST", f"studies/{study}/chat", ASK)
    events_after(page, study, 3)
    w = window(page, f"#/study/{study}")
    w.get_by_role("button", name="Ask").click()
    w.locator(".approval").last.get_by_role("button", name="Approve").click()
    w.locator(".held").get_by_text("It is handed in by itself as soon as").wait_for()
    w.get_by_role("button", name="Take the approval back").click()
    w.locator(".approval").last.get_by_role("button", name="Approve").click()
    time.sleep(2)  # some looks at the study later it still waits
    assert [e["kind"] for e in page.app.chats.get(study).after(0, 0)].count("decided") == 1
    Model(
        page.app.data / EXCHANGE_FOLDER,
        GET,
        decisions(("s2", "main", "no_objection")),
        "Done.",
        GET,
        decisions(("s2", "main", "no_objection")),
        "Done.",
    )
    w.locator(".log").get_by_text("Handed in again.").wait_for(timeout=60_000)
    assert len(page.ok("GET", f"studies/{study}/making")["making"]["agent_versions"]) == 2
    assert w.trouble == []


def test_the_model_that_answers_is_chosen_in_the_chat(start, window):
    page = start()
    page.ok("PUT", "mode", {"mode": "patient"})
    study = example(page)
    page.ok("PUT", "settings", {"kind": "anthropic", "model": "claude-opus-5-6", "api_key": KEY})
    page.ok("PUT", "settings", {"kind": "standin", "model": "standin"})
    w = window(page, f"#/study/{study}")
    w.get_by_role("button", name="Ask").click()
    choice = w.locator("#chat-provider")
    choice.wait_for()
    choice.select_option(label="claude-opus-5-6 · Anthropic")
    w.get_by_text("api.anthropic.com").first.wait_for()  # and is asked about it
    assert page.app.settings.recipient == "anthropic (api.anthropic.com)" and w.trouble == []
