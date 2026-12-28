"""The chat, with a program that plays the language model through the stand-in provider."""

import json
import threading

import pytest
from app_helpers import KEY, PASSWORD, Model, fake_blender, until

QUESTION = {"text": "What does this model show?", "language": "en", "audience": "clinician"}
STANDIN = {"kind": "standin", "model": "standin"}


@pytest.fixture
def ready(start, tmp_path, monkeypatch):
    """A finished test object with the stand-in allowed for it."""
    monkeypatch.setenv("TRASLUZ_BLENDER", str(fake_blender(tmp_path)))
    page = start()
    study = page.ok("POST", "studies/example")["id"]
    page.wait(study, "complete")
    page.ok("PUT", "settings", STANDIN)
    return page, study


class Unused:
    """Stands where a registry goes, for a chat that calls no tool."""

    name = "chat"
    workspace = None


Unused.session = Unused


def allow(page, study):
    recipient = page.ok("GET", f"studies/{study}/chat")["provider"]["recipient"]
    return page.ok("POST", f"studies/{study}/chat/consent", {"recipient": recipient})


def turn(page, study, n=1):
    """The events once ``n`` turns have ended."""
    chat = page.app.chats.get(study)
    until(lambda: [e["kind"] for e in chat.after(0, 0)].count("done") >= n)
    return chat.after(0, 0)


def test_nothing_is_sent_before_a_person_allows_it(ready):
    page, study = ready
    assert page.ok("GET", f"studies/{study}/chat")["state"] == "consent_needed"
    assert page.ask("POST", f"studies/{study}/chat", QUESTION) == (409, {"error": "consent_needed"})
    exchange = page.app.data / "standin"
    assert not exchange.exists() or not list(exchange.iterdir())
    preview = page.ok("GET", f"studies/{study}/chat/preview")
    assert preview["structures"] and "summary" not in preview
    wrong = page.ask("POST", f"studies/{study}/chat/consent", {"recipient": "openai (elsewhere)"})
    assert wrong == (409, {"error": "provider_changed"})
    assert allow(page, study) == {"state": "ready"}


def test_an_answer_and_what_the_page_hears_of_it(ready):
    page, study = ready
    allow(page, study)
    exchange = page.app.data / "standin"
    model = Model(
        exchange,
        [("list_studies", {})],
        "This 3D model was built automatically from the images.",
    )
    page.ok("POST", f"studies/{study}/chat", QUESTION)
    events = turn(page, study)
    assert [e["kind"] for e in events] == ["person", "tool", "tool_result", "assistant", "done"]
    assert events[3]["text"].startswith("This 3D model") and events[3]["check"] in ("clear", "mark")
    assert "arguments" not in events[1] and "result" not in events[2]
    offered = {t["name"] for t in model.requests[0]["request"]["tools"]}
    assert "get_report" in offered and "build_model" not in offered
    audit = (page.app.data / "audit.jsonl").read_text()
    assert '"chat_turn"' in audit and QUESTION["text"] not in audit


def test_events_reach_the_browser_and_resume_where_it_left_off(ready):
    import http.client

    page, study = ready
    allow(page, study)
    Model(page.app.data / "standin", "One.")
    page.ok("POST", f"studies/{study}/chat", QUESTION)
    events = turn(page, study)

    def read(headers, count):
        line = http.client.HTTPConnection(*page.app.server_address, timeout=10)
        line.request(
            "GET", f"/api/studies/{study}/chat/events", headers={"Cookie": page.cookie} | headers
        )
        answer = line.getresponse()
        assert answer.getheader("Content-Type").startswith("text/event-stream")
        found = []
        while len(found) < count:
            row = answer.readline()
            if row.startswith(b"data: "):
                found.append(json.loads(row[6:]))
        line.close()
        return found

    assert read({}, len(events)) == events
    assert read({"Last-Event-ID": "0"}, len(events) - 1) == events[1:]


def test_a_failed_call_is_told_in_the_words_of_the_tool(ready):
    page, study = ready
    allow(page, study)
    Model(page.app.data / "standin", [("get_report", {"report_id": "rp_" + "0" * 16})], "No.")
    page.ok("POST", f"studies/{study}/chat", QUESTION)
    (failed,) = [e for e in turn(page, study) if e["kind"] == "tool_result"]
    assert not failed["ok"] and failed["code"] == "unknown_id"
    assert failed["text"]["en"] and failed["text"]["es"]


def test_a_text_that_names_disease_is_never_sent_to_the_page(ready):
    page, study = ready
    allow(page, study)
    bad = "The images show a tumour in the block."
    Model(page.app.data / "standin", *[bad] * 6)
    page.ok("POST", f"studies/{study}/chat", QUESTION)
    events = turn(page, study)
    assert "tumour" not in json.dumps(events)
    tries = [e for e in events if e["kind"] == "assistant"]
    assert [(e["text"], e["check"], e["sentences"]) for e in tries] == [
        (None, "again", 1),
        (None, "withhold", 1),
    ]
    log = page.app.store.workspace(*page.app.store.get(study).key).private / "chat-audit.jsonl"
    (line,) = map(json.loads, log.read_text().splitlines())
    assert line["second_try"] == "withheld" and "tumour" not in log.read_text()


def test_the_page_hears_how_many_sentences_were_stopped_and_no_word_of_them():
    from trasluz.agent.events import Event
    from trasluz.app.chat import Chat

    def problem(level, *sentences):
        return {"rule": "r", "detail": "SECRET", "level": level, "sentences": [*sentences]}

    found = [problem("withhold", "SECRET 1", "SECRET 2"), problem("withhold", "SECRET 2")]
    found.append(problem("mark", "SECRET 3"))
    checked = {"verdict": "withhold", "problems": found}

    class Session:
        def send(self, _):
            for final, again in ((False, False), (True, True)):
                data = {"text": "SECRET", "checked": checked, "final": final, "again": again}
                yield Event("assistant_text", data)
            yield Event("done", {"outcome": "answered"})

    chat = Chat(Session(), Unused, lambda: None, modelling=True)
    chat.send("Go on.")
    until(lambda: chat.after(0, 0)[-1]["kind"] == "done")
    said = [e for e in chat.after(0, 0) if e["kind"] == "assistant"]
    assert [(e["check"], e["final"]) for e in said] == [("withhold", False), ("again", True)]
    assert all(e["sentences"] == 2 and e["modelling"] for e in said)
    assert "SECRET" not in json.dumps(said)


def test_a_person_reads_that_an_answer_is_written_again(ready, chrome):
    page, study = ready
    allow(page, study)
    page.ok("PUT", "mode", {"mode": "patient"})
    folder = page.app.data / "standin"
    context = chrome.new_context(locale="en-US")
    window = context.new_page()
    trouble = []
    window.on("pageerror", lambda e: trouble.append(str(e)))
    window.goto(page.app.url)
    window.get_by_label("Password").fill(PASSWORD)
    window.get_by_role("button", name="Log in").click()
    window.goto(f"{page.app.url}#/study/{study}")
    window.get_by_role("button", name="I have read this").click()
    window.get_by_role("button", name="Ask").click()
    log = window.locator(".log")
    again = "The answer is being written again: the automatic check stopped {}."
    stopped = "An answer was withheld because the automatic check did not accept {}."
    bad = "The images show a tumour in the block."

    def ask(answer):
        Model(folder, answer)
        window.get_by_label("Your question").fill("What is it?")
        window.get_by_role("button", name="Send").click()

    # The second try passes: nothing is left to say about the first.
    ask(bad)
    log.get_by_text(again.format("one sentence")).wait_for()
    Model(folder, "Your answer was received.")
    log.get_by_text("Your answer was received.").wait_for()
    assert log.locator(".withheld").count() == 0
    # It does not: how many sentences, and what to do.
    ask(bad)
    log.get_by_text(again.format("one sentence")).wait_for()
    Model(folder, f"{bad} Everything is normal.")
    log.get_by_text(stopped.format("2 sentences")).wait_for()
    (said,) = log.locator(".withheld").all_inner_texts()
    assert said.endswith("The report has the approved text. You can ask for it again.")
    # Where the agent may work on the model, the report says nothing about its work.
    page.app.chats.get(study)._modelling = True
    ask(bad)
    log.get_by_text(again.format("one sentence")).wait_for()
    Model(folder, bad)
    log.get_by_text(stopped.format("one sentence")).wait_for()
    said = log.locator(".withheld").all_inner_texts()[-1]
    assert said.endswith("The changes to the model are not affected. You can ask for it again.")
    window.locator("label[lang=es]").click()
    log.get_by_text(
        "no aceptó una frase. Esto no afecta a los cambios del modelo. Puede"
    ).wait_for()
    assert "tumour" not in window.content()
    context.close()
    assert trouble == []


@pytest.mark.parametrize("approved", [True, False])
def test_an_order_waits_for_a_persons_answer(ready, approved):
    page, study = ready
    allow(page, study)
    before = len(page.ok("GET", f"studies/{study}/pictures")["orders"])
    Model(
        page.app.data / "standin",
        [("list_studies", {})],
        [
            "This needs your answer first.",
            ("render_view", {"report_id": "<report_id>", "views": ["superior"]}),
        ],
        "Your answer was received.",
        "Your answer was received.",
    )
    page.ok("POST", f"studies/{study}/chat", QUESTION)
    events = turn(page, study)
    asked = [e for e in events if e["kind"] == "approval"]
    assert len(asked) == 1, events
    # What the model says beside its order stands before the question.
    beside = events[events.index(asked[0]) - 2]
    assert (beside["kind"], beside["text"]) == ("assistant", "This needs your answer first.")
    assert asked[0]["tool"] == "render_view" and asked[0]["arguments"]["views"] == ["superior"]
    assert len(page.ok("GET", f"studies/{study}/pictures")["orders"]) == before
    approval = f"studies/{study}/chat/approvals/{asked[0]['approval_id']}"
    page.ok("POST", approval, {"approved": approved})
    assert page.ask("POST", approval, {"approved": True})[0] == 409  # one answer only
    events = turn(page, study, 2)
    assert [e["approved"] for e in events if e["kind"] == "decided"] == [approved]
    assert len([e for e in events if e["kind"] == "approval"]) == 1
    if approved:
        orders = until(
            lambda: [
                o
                for o in page.ok("GET", f"studies/{study}/pictures")["orders"][before:]
                if o["status"] == "rendered"
            ]
        )
        assert [p["file"] for p in orders[0]["pictures"]] == ["superior.png"]
    else:
        assert len(page.ok("GET", f"studies/{study}/pictures")["orders"]) == before


def test_an_answer_that_quotes_an_unapproved_text_waits_for_the_approval():
    from trasluz.agent.events import Event
    from trasluz.app.chat import Chat

    text = {
        "summary": "This 3D model was built by computer from the images. It covers 4 structures.",
        "approval": {"state": "waiting", "approval_id": "0" * 12},
        "shared": {"notice": "This is not a medical device and it does not diagnose."},
    }

    class Session:
        def send(self, _):
            yield Event(
                "tool_result", {"name": "get_report_text", "ok": True, "result": {"text": text}}
            )
            for words in (text["shared"]["notice"], f"It says: {text['summary']}"):
                yield Event("assistant_text", {"text": words, "checked": {"verdict": "clear"}})
            yield Event("done", {"outcome": "answered"})

    chat = Chat(Session(), Unused, lambda: None)
    chat.send("What does it say?")
    until(lambda: chat.after(0, 0)[-1]["kind"] == "done")
    said = [(e["text"], e["check"]) for e in chat.after(0, 0) if e["kind"] == "assistant"]
    assert said == [(text["shared"]["notice"], "clear"), (None, "held")]
    assert "text_waiting" in [e["kind"] for e in chat.after(0, 0)]
    chat.text_approved("0" * 12)
    assert chat.after(0, 0)[-1]["text"].endswith(text["summary"])


def test_a_conversation_that_ends_tells_its_provider_once_no_turn_runs():
    from trasluz.agent.events import Event
    from trasluz.app.chat import Chat

    go_on = threading.Event()

    class Session:
        running, closed = False, []

        def send(self, _):
            self.running = True
            try:
                yield Event("assistant_text", {"text": "One.", "checked": {"verdict": "clear"}})
                go_on.wait(10)
                yield Event("assistant_text", {"text": "Two.", "checked": {"verdict": "clear"}})
                yield Event("assistant_text", {"text": "Three.", "checked": {"verdict": "clear"}})
            finally:
                self.running = False

        def close(self):
            self.closed.append(not self.running)
            return not self.running

    session = Session()
    chat = Chat(session, Unused, lambda: None)
    chat.send("Hello")
    until(lambda: [e for e in chat.after(0, 0) if e["kind"] == "assistant"])
    chat.close()
    assert session.closed == []
    go_on.set()
    until(lambda: session.closed)
    assert session.closed == [True]
    assert "Three." not in [e.get("text") for e in chat.after(0, 0)]

    quiet = Session()
    quiet.closed = []
    Chat(quiet, Unused, lambda: None).close()
    assert quiet.closed == [True]


def test_only_a_models_text_waits_and_the_page_says_what_to_do(ready):
    from trasluz.tools import TextApprovals
    from trasluz.tools.wording import own

    page, study = ready
    run = page.app.store.get(study).run
    approvals = TextApprovals(page.app.store.workspace(study))
    text = {"audience": "patient", "language": "en", "summary": "One.", "structures": []}
    waiting, _ = approvals.submit(run, text | {"source": "model"})
    approvals.submit(run, text | {"source": "templates"})
    (shown,) = page.ok("GET", f"studies/{study}/chat")["texts"]
    assert shown["approval_id"] == waiting and shown["text"]["summary"] == "One."
    assert shown["what_to_do"] == own("text_approval", "waiting")
    page.ok("POST", f"studies/{study}/chat/texts/{waiting}", {})
    assert page.ok("GET", f"studies/{study}/chat")["texts"] == []


def test_another_provider_ends_the_conversation_and_the_consent(ready):
    page, study = ready
    allow(page, study)
    Model(page.app.data / "standin", "One.")
    page.ok("POST", f"studies/{study}/chat", QUESTION)
    turn(page, study)
    page.ok("PUT", "settings", {"kind": "anthropic", "model": "claude-opus-5-6", "api_key": KEY})
    assert (page.app.data / "standin" / "SESSION-FINISHED").exists()
    now = page.ok("GET", f"studies/{study}/chat")
    assert now["state"] == "consent_needed" and not now["open"]
    page.app.store.update(study, kind="personal")
    page.ok("PUT", "settings", {"kind": "deepseek", "model": "deepseek-flash", "api_key": KEY})
    now = page.ok("GET", f"studies/{study}/chat")
    assert now["state"] == "provider_not_for_personal" and "Nothing was sent" in now["text"]["en"]


def test_the_connection_test_gives_a_fixed_sentence(start):
    page = start(worker=False)
    assert page.ask("POST", "settings/test") == (409, {"error": "no_provider"})
    page.ok("PUT", "settings", STANDIN)
    assert page.ok("POST", "settings/test") == {"ok": True, "text": None}
    server = {"kind": "openai_compatible", "model": "m", "base_url": "http://127.0.0.1:1/v1"}
    page.ok("PUT", "settings", server | {"api_key": KEY})
    answer = page.ok("POST", "settings/test")
    assert not answer["ok"] and answer["text"]["es"] == "No se pudo conectar con el proveedor."


def test_without_the_agent_package_the_rest_works(start, monkeypatch):
    monkeypatch.setattr("trasluz.app.server.load_agent", lambda: None)
    page = start()
    study = page.ok("POST", "studies/example")["id"]
    assert page.wait(study, "complete")["viewer"]
    page.ok("PUT", "settings", STANDIN)
    assert page.ok("GET", f"studies/{study}/chat")["state"] == "no_provider"
    assert page.ask("POST", "settings/test") == (200, {"ok": False, "text": None})
    assert page.ok("GET", "installation")["agent"] is False
