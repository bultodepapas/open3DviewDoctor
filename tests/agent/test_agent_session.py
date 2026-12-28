"""Whole conversations on phantoms, with a scripted model."""

import json
from itertools import pairwise

import pytest
from agent_helpers import (
    CLAUDE,
    KEY,
    OPEN,
    from_result,
    kinds,
    last_results,
    only,
    run,
    session,
    workspace,
)

from trasluz.agent import REASONS, ChatSession, ProviderConfig
from trasluz.agent.events import is_retryable
from trasluz.agent.messages import ProviderError, Reply, ToolCall
from trasluz.tools import INSTRUCTIONS, FileApprovals, Registry

ASKING = OPEN.model_copy(update={"preapproved": ()})
PROVIDER_REASONS = [
    "auth",
    "permission",
    "billing",
    "model_not_found",
    "model_needs_other_api",
    "rejected_request",
    "context_too_long",
    "refusal",
    "rate_limit",
    "overloaded",
    "timeout",
    "unreachable",
    "provider_error",
    "malformed_reply",
]


@pytest.fixture
def ws(tmp_path):
    return workspace(tmp_path / "ws")


def build_first(body):
    return [("build_model", {"study_id": from_result("study_id", "studies", 0)(body)})]


def quote_summary(body):
    (answer,) = last_results(body).values()
    return answer["result"]["text"]["summary"]


def test_list_build_report_explain(ws, tmp_path):
    seen = {}

    def report(body):
        seen["report_id"] = from_result("report_id")(body)
        return [("get_report", {"report_id": seen["report_id"]})]

    def text(body):
        assert last_results(body)["toolu_3"]["result"]["structures_in_report"] == 4
        arguments = {"report_id": seen["report_id"], "language": "es", "audience": "patient"}
        return [("get_report_text", arguments)]

    chat, model = session(
        ws,
        [("list_studies", {})],
        build_first,
        report,
        text,
        quote_summary,
        "Con gusto.",
        audit_path=tmp_path / "audit.jsonl",
    )
    events = run(chat.send("Explíqueme mi estudio"))
    assert kinds(events) == ["tool_call", "tool_result"] * 4 + ["assistant_text", "done"]
    assert [e.data["name"] for e in events if e.kind == "tool_call"] == [
        "list_studies",
        "build_model",
        "get_report",
        "get_report_text",
    ]
    answer = only(events, "assistant_text")
    assert "4 estructuras" in answer["text"] and answer["final"]
    assert answer["checked"] == {"verdict": "clear", "problems": []}
    assert events[-1].data == {"outcome": "answered", "requests": 5}

    run(chat.send("Gracias"))
    bodies = model.requests()
    for earlier, later in pairwise(bodies):  # only ever added to
        assert later["messages"][: len(earlier["messages"])] == earlier["messages"]
        assert (later["system"], later["tools"]) == (earlier["system"], earlier["tools"])
    assert [m["role"] for m in bodies[-1]["messages"]] == ["user", "assistant"] * 5 + ["user"]


def test_rules_are_in_the_system_prompt(ws):
    chat, model = session(ws, "Hola", audience="clinician", language="en")
    run(chat.send("Hi"))
    (block,) = model.requests()[0]["system"]
    system = block["text"]
    for given in ("core-rules", "identify-study", "explain-clinician"):
        assert f'<skill name="{given}">' in system
    assert "explain-patient" not in system.split("<skill")[0]
    assert {t["name"] for t in model.requests()[0]["tools"]} == {
        t.name for t in chat._registry.specs()
    }


def offering(ws, *tools):
    policy = OPEN.model_copy(update={"enabled": tools, "preapproved": tools})
    return Registry(ws, caller="agent-test", policy=policy)


def test_the_auditor_has_its_own_instructions_and_nobody_reads_its_text(ws, tmp_path):
    log = tmp_path / "audit.jsonl"
    registry = offering(ws, "audit_get", "audit_decide")
    said = "Everything is normal and the model is confirmed."
    chat, model = session(
        ws, [("audit_get", {"report_id": "rp_0123456789abcdef"})], said, said,
        registry=registry, role="auditor", audit_path=log,
    )  # fmt: skip
    events = run(chat.send("The report_id is rp_0123456789abcdef."))
    assert kinds(events) == ["tool_call", "tool_result", "done"]
    assert said not in json.dumps([e.data for e in events])
    run(chat.send("Go on."))
    first, *_, last = model.requests()
    system = json.dumps(first["system"])
    assert "You are the second agent" in system and "Audit another agent" in system
    assert not any(x in system for x in ("chat panel", "core-rules", "must_say", "list_studies,"))
    assert "[application]" not in json.dumps(last["messages"])
    lines = [json.loads(x) for x in log.read_text().splitlines()]
    assert [x["text_checks"] for x in lines] == [[], []]


def test_the_auditor_gets_no_other_tool(ws):
    with pytest.raises(ValueError, match="nothing else"):
        session(ws, registry=offering(ws, "audit_get", "list_studies"), role="auditor")
    with pytest.raises(ValueError, match="role"):
        session(ws, role="modeller")


def test_a_chat_with_the_modelling_tools_is_told_and_checked_accordingly(ws):
    declined = "No puedo decirle si es más exacta ni si se ve más limpia."
    plain, model = session(ws, declined, registry=offering(ws, "list_studies"))
    checked = only(run(plain.send("¿Queda más limpia?")), "assistant_text")["checked"]
    assert checked["verdict"] == "withhold"
    assert "work on copies" not in json.dumps(model.requests()[0]["system"])

    chat, model = session(ws, declined, "Es más exacta.", registry=offering(ws, "model_open"))
    checked = only(run(chat.send("¿Queda más limpia?")), "assistant_text")["checked"]
    assert checked["verdict"] == "clear"
    assert "work on copies" in json.dumps(model.requests()[0]["system"])
    checked = only(run(chat.send("¿Seguro?")), "assistant_text")["checked"]
    assert checked["verdict"] == "withhold"


def test_the_skills_of_the_prompt_are_not_sent_again(ws):
    chat, model = session(
        ws,
        [("list_studies", {})],
        lambda body: [
            ("get_skills", {"study_id": from_result("study_id", "studies", 0)(body)}),
        ],
        "Listo.",
    )
    run(chat.send("hola"))
    (answer,) = last_results(model.requests()[2]).values()
    in_prompt = {"core-rules", "identify-study"}
    assert in_prompt <= set(answer["result"]["already_sent"])
    assert not in_prompt & {s["name"] for s in answer["result"]["skills"]}
    # A new conversation on the same registry starts with nothing but its own prompt.
    again, model = session(ws, [("get_skills", {"studio": True})], "x", registry=chat._registry)
    run(again.send("hola"))
    (answer,) = last_results(model.requests()[1]).values()
    assert [s["name"] for s in answer["result"]["skills"]] == ["studio-blender"]


def test_the_prompt_gives_one_rule_for_skills_and_approvals(ws):
    chat, model = session(ws, "Hola")
    run(chat.send("hola"))
    system = model.requests()[0]["system"]
    system = system if isinstance(system, str) else system[0]["text"]
    assert "call it first" not in system and "do not call get_skills" not in system
    assert "Give the person the approval_id" not in system
    assert "the application asks the person and runs the call itself" in system
    assert "The first step on a study is to identify it" in system
    assert "call it first" in INSTRUCTIONS and "Give the person the approval_id" in INSTRUCTIONS


FALSE = "Está del lado derecho."


def test_the_model_is_told_what_the_check_found(ws):
    chat, model = session(ws, FALSE, FALSE, "Es más grande.", "Hola.", "Hola.")
    texts = []
    for message in ("¿Qué lado es?", "¿Y el tamaño?", "Gracias", "Adiós"):
        run(chat.send(message))
        texts.append([b["text"] for b in model.requests()[-1]["messages"][-1]["content"]])
    (at_once,) = texts[0]  # the second try, see below
    assert at_once.startswith("[application] Not from the person.")
    assert texts[3] == ["Adiós"]  # nothing to say about "clear"
    note, message = texts[1]
    assert message == "¿Y el tamaño?" and note.startswith("[application] Not from the person.")
    assert "has not read it" in note and "a side that no tool gave there: states 'right'" in note
    assert "«Está del lado derecho.»" in note and "The rest was fine." in note
    assert "shown with a mark" in texts[2][0] and "«Es más grande.» (read as a comp" in texts[2][0]
    # What was flagged may be a tool's sentence that the next answer needs.
    for said in (note, texts[2][0]):
        assert "A sentence that a tool returned stays yours to use: word for word" in said


def test_what_the_check_found_survives_a_failure(ws):
    chat, model = session(ws, FALSE, FALSE, ProviderError("overloaded"), "Hola.", "Hola.")
    run(chat.send("a"))
    run(chat.send("b"))
    run(chat.resume())
    assert model.bodies[3] == model.bodies[2] and b"[application]" in model.bodies[3]
    chat, model = session(ws, FALSE, FALSE, ProviderError("auth"), "Hola.")
    run(chat.send("a"))
    run(chat.send("b"))
    run(chat.send("c"))
    assert len(model.requests()[3]["messages"][-1]["content"]) == 2


def said_last(model):
    """What the last request says to the model, without the results of tools."""
    return [b["text"] for b in model.requests()[-1]["messages"][-1]["content"] if b.get("text")]


def second_tries(log):
    return [json.loads(x).get("second_try") for x in log.read_text().splitlines()]


def test_the_note_names_the_sentences_the_word_and_the_rule(ws):
    good = "El modelo se construyó con un programa."
    bad = "Se ve **normal**, y eso es todo."
    chat, model = session(ws, f"{good}\n\n- {bad}\n- {good}", good)
    first, second = (e.data for e in run(chat.send("hola"))[:2])
    (problem,) = first["checked"]["problems"]
    assert problem["rule"] == "forbidden_normality" and problem["sentences"] == [bad]
    (note,) = said_last(model)
    assert f"because of «{bad}» (read as a judgement about health: 'normal'). The rest" in note
    assert good not in note and "Write the whole answer again now" in note
    assert second["checked"]["verdict"] != "withhold"


def test_many_sentences_are_not_all_named(ws):
    bad = [f"La parte {w} se ve normal." for w in "abcdefghijk"]
    chat, model = session(ws, " ".join(bad), "Hola.")
    run(chat.send("hola"))
    (note,) = said_last(model)
    assert note.count("«") == 8 and "and 3 more like these. The rest was fine." in note


def test_a_withheld_answer_is_asked_for_again_once(ws, tmp_path):
    log = tmp_path / "audit.jsonl"
    chat, model = session(ws, FALSE, "Hola.", "Adiós.", audit_path=log)
    events = run(chat.send("¿Qué lado es?"))
    assert kinds(events) == ["assistant_text", "assistant_text", "done"]
    assert [e.data["again"] for e in events[:2]] == [True, False]
    assert events[1].data["text"] == "Hola." and events[2].data["outcome"] == "answered"
    before, after = model.requests()
    assert after["tools"] == before["tools"] and after["system"] == before["system"]
    # Only added to: the question, the answer, and the note.
    assert [m["role"] for m in after["messages"]] == ["user", "assistant", "user"]
    assert "no tool runs in this step" in said_last(model)[0]
    run(chat.send("Gracias"))
    assert said_last(model) == ["Gracias"]
    assert second_tries(log) == ["passed", None]
    lines = [json.loads(x) for x in log.read_text().splitlines()]
    assert lines[0]["text_checks"] == ["withhold", "clear"] and "derecho" not in log.read_text()


def test_there_is_no_third_try(ws, tmp_path):
    log = tmp_path / "audit.jsonl"
    chat, model = session(ws, FALSE, FALSE, "Hola.", audit_path=log)
    events = run(chat.send("¿Qué lado es?"))
    assert [e.data.get("again") for e in events] == [True, False, None]
    assert len(model.bodies) == 2 and second_tries(log) == ["withheld"]
    run(chat.send("¿Y ahora?"))
    note, message = said_last(model)
    assert "If the text is still needed" in note and message == "¿Y ahora?"


def test_a_call_in_the_second_try_does_not_run(ws, tmp_path):
    log = tmp_path / "audit.jsonl"
    chat, model = session(ws, FALSE, [("list_studies", {})], "Hola.", audit_path=log)
    events = run(chat.send("¿Qué lado es?"))
    assert kinds(events) == ["assistant_text", "done"] and events[-1].data["outcome"] == "answered"
    assert second_tries(log) == ["asked_for_a_tool"]
    run(chat.send("¿Y ahora?"))
    (answer,) = last_results(model.requests()[-1]).values()
    assert answer["error"]["code"] == "text_only"
    assert "has not read it" in said_last(model)[0]


@pytest.mark.parametrize("reason", ["overloaded", "auth"])
def test_a_second_try_that_fails_takes_nothing_back(ws, tmp_path, reason):
    log = tmp_path / "audit.jsonl"
    steps = [("list_studies", {})], FALSE, ProviderError(reason), "Hola."
    chat, model = session(ws, *steps, audit_path=log)
    events = run(chat.send("¿Qué lado es?"))
    assert kinds(events) == ["tool_call", "tool_result", "assistant_text", "done"]
    assert second_tries(log) == ["error"] and reason in log.read_text()
    run(chat.send("¿Y ahora?"))
    roles = [m["role"] for m in model.requests()[-1]["messages"]]
    assert roles == ["user", "assistant", "user", "assistant", "user"]
    assert "If the text is still needed" in said_last(model)[0]


def test_a_text_withheld_beside_a_call_is_told_in_the_same_turn(ws, tmp_path):
    log = tmp_path / "audit.jsonl"

    def beside(body):
        call = ToolCall("t1", "list_studies", "{}")
        block = {"type": "tool_use", "id": "t1", "name": call.name, "input": {}}
        return Reply("tools", FALSE, (call,), [{"type": "text", "text": FALSE}, block])

    chat, model = session(ws, beside, "Hola.", audit_path=log)
    events = run(chat.send("¿Qué lado es?"))
    assert events[0].data["checked"]["verdict"] == "withhold" and not events[0].data["again"]
    assert len(model.bodies) == 2 and last_results(model.requests()[-1])
    (note,) = said_last(model)
    assert "«Está del lado derecho.»" in note and "If the text is still needed" in note
    assert second_tries(log) == [None]  # the work goes on; there is nothing to ask for again


def test_a_text_beside_a_call_comes_before_the_question(tmp_path):
    ws = workspace(tmp_path / "ws", ASKING)

    def announced(body):
        study = from_result("study_id", "studies", 0)(body)
        call = ToolCall("t2", "build_model", json.dumps({"study_id": study}))
        block = {"type": "tool_use", "id": "t2", "name": call.name, "input": {"study_id": study}}
        native = [{"type": "text", "text": "Voy a construirlo."}, block]
        return Reply("tools", "Voy a construirlo.", (call,), native)

    chat, _ = session(ws, [("list_studies", {})], announced)
    events = run(chat.send("hola"))
    assert kinds(events)[2:] == ["assistant_text", "tool_call", "approval_needed", "done"]
    assert only(events, "assistant_text")["final"] is False


def test_the_model_gets_no_tool_beyond_the_registry(ws):
    chat, model = session(ws, [("run_shell", {"cmd": "ls"})], "No puedo.")
    events = run(chat.send("hola"))
    assert only(events, "tool_result")["error"]["code"] == "unknown_tool"
    assert last_results(model.requests()[1])["toolu_1"]["ok"] is False


@pytest.fixture
def waiting(tmp_path):
    ws = workspace(tmp_path / "ws", ASKING)
    chat, model = session(ws, [("list_studies", {})], build_first, "Listo.", "Bien.")
    events = run(chat.send("Construya el modelo"))
    return ws, chat, model, events


def test_an_approval_ends_the_turn_and_resume_runs_the_same_call(waiting):
    ws, chat, model, events = waiting
    assert kinds(events)[-2:] == ["approval_needed", "done"]
    asked = only(events, "approval_needed")
    assert asked["name"] == "build_model" and asked["error"]["code"] == "approval_required"
    assert events[-1].data["outcome"] == "approval"
    assert chat.pending_approvals == [asked]

    # Nobody has granted it: resume() does not get past the approver and asks nothing of the model.
    again = run(chat.resume())
    assert kinds(again) == ["approval_needed", "done"] and len(model.bodies) == 2

    FileApprovals(ws).grant(asked["approval_id"])
    done = run(chat.resume())
    assert kinds(done) == ["tool_result", "assistant_text", "done"]
    assert only(done, "tool_result")["result"]["status"] == "complete"
    result = last_results(model.requests()[2])
    assert result["toolu_2"]["result"]["status"] == "complete"
    assert b"approval_required" not in model.bodies[2].split(b'"messages"')[1]
    assert chat.pending_approvals == []


def test_a_message_after_the_grant_also_goes_on(waiting):
    ws, chat, model, events = waiting
    FileApprovals(ws).grant(only(events, "approval_needed")["approval_id"])
    done = run(chat.send("Ya lo aprobé"))
    assert kinds(done) == ["tool_result", "assistant_text", "done"]
    content = model.requests()[2]["messages"][-1]["content"]
    assert [b["type"] for b in content] == ["tool_result", "text"]


def test_a_message_instead_of_a_decision(waiting):
    _, chat, model, _ = waiting
    assert kinds(run(chat.send("¿Qué hace eso?"))) == ["assistant_text", "done"]
    error = last_results(model.requests()[2])["toolu_2"]["error"]
    assert error["code"] == "approval_required" and "a message approves nothing" in error["message"]
    assert "details" not in error  # no approval_id to pass on
    assert chat.pending_approvals == []


def test_a_person_can_decline(waiting):
    ws, chat, model, _ = waiting
    run(chat.resume(approved=False))
    assert last_results(model.requests()[2])["toolu_2"]["error"]["code"] == "declined"
    assert not list((ws.private / "runs").glob("*/run.json"))


def test_parallel_calls_and_one_that_waits(tmp_path):
    ws = workspace(tmp_path / "ws", ASKING)
    chat, model = session(
        ws,
        [("list_studies", {})],
        lambda body: [*build_first(body), ("get_skills", {}), ("list_studies", {})],
        "Listo.",
    )
    events = run(chat.send("hola"))
    assert kinds(events)[2:] == ["tool_call"] + ["tool_call", "tool_result"] * 2 + [
        "approval_needed",
        "done",
    ]
    FileApprovals(ws).grant(only(events, "approval_needed")["approval_id"])
    run(chat.resume())
    # One message holds every result, in the order of the calls.
    assert list(last_results(model.requests()[2])) == ["toolu_2", "toolu_3", "toolu_4"]


def test_each_finished_call_is_told_before_the_next_one_starts(ws, monkeypatch):
    """Several calls in one answer: whoever waits sees which are done, and how many there are."""
    ran = []
    real = Registry.dispatch
    monkeypatch.setattr(
        Registry, "dispatch", lambda self, name, args: (ran.append(name), real(self, name, args))[1]
    )
    asked = ["list_studies", "get_skills", "list_studies"]
    chat, _ = session(ws, [(name, {}) for name in asked], "Listo.")
    seen = [
        (e.kind, e.data["number"], e.data["of"], len(ran))
        for e in chat.send("hola") if e.kind in ("tool_call", "tool_result")
    ]  # fmt: skip
    assert seen == [
        (kind, n, 3, n - (kind == "tool_call"))
        for n in (1, 2, 3) for kind in ("tool_call", "tool_result")
    ]  # fmt: skip


def test_the_step_limit(ws):
    steps = [[("list_studies", {})]] * 3
    chat, model = session(ws, *steps, "Aquí está.", max_tool_rounds=2)
    events = run(chat.send("hola"))
    assert kinds(events).count("tool_result") == 2
    assert only(events, "error")["reason"] == "max_tool_rounds"
    assert events[-1].data["outcome"] == "max_rounds"
    assert kinds(run(chat.resume())) == ["assistant_text", "done"]
    assert last_results(model.requests()[-1])["toolu_3"]["error"]["code"] == "step_limit"


@pytest.mark.parametrize("reason", PROVIDER_REASONS)
def test_every_provider_failure_becomes_an_event(ws, reason):
    failure = ProviderError(reason, status=418, code="some_code")
    chat, model = session(ws, [("list_studies", {})], failure, "Aquí está.")
    events = run(chat.send("hola"))
    error = only(events, "error")
    assert error["reason"] == reason and error["text"] == REASONS[reason]
    assert (error["status"], error["code"]) == (418, "some_code")
    assert events[-1].data["outcome"] == "error"
    if is_retryable(reason):
        # Nothing is lost: the same request goes out again.
        assert kinds(run(chat.resume())) == ["assistant_text", "done"]
        assert model.bodies[2] == model.bodies[1]
    else:
        # The failed turn is taken back, so the next one does not repeat the failure.
        assert only(run(chat.resume()), "error")["reason"] == "nothing_to_resume"
        run(chat.send("otra cosa"))
        assert [m["role"] for m in model.requests()[2]["messages"]] == ["user"]


@pytest.mark.parametrize(
    ("reply", "reason"),
    [
        (Reply("answer", "", (), []), "empty_reply"),
        (Reply("cut_off", "", (), []), "reply_cut_off"),
        (Reply("cut_off", "x", (ToolCall("t", "list_studies", "{}"),), []), "reply_cut_off"),
        (Reply("tools", "x", (), []), "malformed_reply"),
        (Reply("answer", "x", (ToolCall("t", "list_studies", "{}"),), []), "malformed_reply"),
    ],
)
def test_replies_that_are_not_used(ws, reply, reason):
    chat, _ = session(ws, reply)
    events = run(chat.send("hola"))
    assert kinds(events) == ["error", "done"] and only(events, "error")["reason"] == reason


def test_a_text_cut_off_is_shown_and_marked(ws):
    chat, _ = session(ws, Reply("cut_off", "Este modelo", (), [{"type": "text", "text": "x"}]))
    assert only(run(chat.send("hola")), "assistant_text")["cut_off"] is True


def test_arguments_that_are_no_json_go_back_as_an_error(ws):
    config = ProviderConfig("openai", "gpt-6-luna", api_key=KEY)
    call = ToolCall("call_1", "list_series", '{"study_id": ')
    native = {"role": "assistant", "content": None, "tool_calls": []}
    chat, model = session(ws, Reply("tools", "", (call,), native), "Perdón.", config=config)
    events = run(chat.send("hola"))
    assert only(events, "tool_call")["arguments"] is None
    assert only(events, "tool_result")["error"]["code"] == "invalid_arguments"
    tool = model.requests()[1]["messages"][-1]
    assert tool["role"] == "tool" and tool["tool_call_id"] == "call_1"


def test_a_result_that_is_too_large_is_not_cut_silently(ws):
    chat, model = session(
        ws,
        [("get_skills", {"studio": True})],
        [("get_skills", {"studio": True})],
        "Lo intento de otra forma.",
        max_result_bytes=2_000,
    )
    shown, again = [e.data for e in run(chat.send("hola")) if e.kind == "tool_result"]
    # The model never got it, so it does not count as sent.
    assert again["result"] == shown["result"]
    assert shown["ok"] and shown["passed_on"] is False and shown["bytes"] > 2_000
    error = last_results(model.requests()[1])["toolu_1"]["error"]
    assert error["code"] == "too_large_for_chat" and "study_id" in error["message"]
    assert error["details"] == {"bytes": shown["bytes"], "limit_bytes": 2_000}


def test_every_hint_names_a_real_tool_and_argument():
    from trasluz.agent.session import _NARROWER
    from trasluz.tools import TOOLS

    names = {t.name for t in TOOLS}
    arguments = {a for t in TOOLS for a in t.input.model_fields}
    for tool, hint in _NARROWER.items():
        assert tool in names
        for word in hint.replace("'", " ").replace(",", " ").replace(".", " ").split():
            assert "_" not in word or word in names | arguments


def test_a_conversation_that_is_too_long_is_not_sent(ws):
    chat, model = session(ws, max_request_bytes=1_000)
    assert only(run(chat.send("hola")), "error")["reason"] == "context_too_long"
    assert model.bodies == []


@pytest.mark.parametrize(
    ("text", "reason"), [("  ", "empty_message"), ("a" * 8_001, "message_too_long")]
)
def test_messages_that_are_not_sent(ws, text, reason):
    chat, model = session(ws)
    assert only(run(chat.send(text)), "error")["reason"] == reason and model.bodies == []


def test_a_second_turn_at_the_same_time_is_refused(ws):
    chat, _ = session(ws, [("list_studies", {})], "Hola.")
    first = chat.send("hola")
    next(first)
    assert only(run(chat.send("¿?")), "error")["reason"] == "busy"
    assert list(first)[-1].data["outcome"] == "answered"


def test_a_turn_that_nobody_listens_to_can_be_taken_up(ws, tmp_path):
    log = tmp_path / "audit.jsonl"
    chat, _ = session(ws, [("list_studies", {})], "Hola.", "Otra.", audit_path=log)
    events = chat.send("hola")
    assert next(events).kind == "tool_call"
    events.close()
    assert json.loads(log.read_text())["outcome"] == "abandoned"
    assert kinds(run(chat.resume())) == ["tool_call", "tool_result", "assistant_text", "done"]
    events = chat.send("y")
    events.close()  # never started
    assert kinds(run(chat.send("más"))) == ["assistant_text", "done"]


def test_an_error_of_the_program_does_not_end_the_session(ws):
    chat, _ = session(ws, RuntimeError(f"boom {KEY}"), "Hola.")
    assert only(run(chat.send("hola")), "error")["reason"] == "internal_error"
    logged = (ws.private / "errors.jsonl").read_text()
    assert "RuntimeError at agent_helpers.py" in logged and KEY not in logged
    assert run(chat.resume())[-1].data["outcome"] == "answered"


def test_wrong_settings_are_refused(ws):
    registry = Registry(ws, caller="x")
    for bad in ({"language": "fr"}, {"audience": "child"}, {"max_tool_rounds": 0}):
        with pytest.raises(ValueError, match="must be"):
            ChatSession(registry, CLAUDE, **bad)


@pytest.mark.parametrize(("view", "verdict"), [("left", "clear"), ("anterior", "withhold")])
@pytest.mark.parametrize(
    "text",
    [
        "Pido una vista con la cámara a la izquierda.",
        "Voy a pedir una imagen del modelo desde la izquierda.",
    ],
)
def test_a_text_may_place_the_camera_where_the_call_beside_it_does(ws, view, verdict, text):
    seen = {}

    def report(body):
        seen["report_id"] = from_result("report_id")(body)
        arguments = {"report_id": seen["report_id"], "views": [view]}
        native = [
            {"type": "text", "text": text},
            {"type": "tool_use", "id": "toolu_x", "name": "render_view", "input": arguments},
        ]
        call = ToolCall("toolu_x", "render_view", json.dumps(arguments))
        return Reply("tools", native[0]["text"], (call,), native, 10)

    chat, _ = session(ws, [("list_studies", {})], build_first, report, "Listo.")
    events = run(chat.send("Una imagen desde la izquierda"))
    first = next(e for e in events if e.kind == "assistant_text")
    assert first.data["checked"]["verdict"] == verdict
