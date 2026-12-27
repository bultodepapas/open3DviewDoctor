"""The exchange through files, with a thread that plays the stand-in agent."""

import json
import re
import threading
import time
from pathlib import Path

import pytest
from agent_helpers import kinds, last_results, only, run, workspace, write_atomically

from trasluz import agent
from trasluz.agent import ChatSession, ProviderConfig
from trasluz.agent.messages import ProviderError
from trasluz.agent.providers import make_provider, standin
from trasluz.tools import Registry


def make(folder, timeout_s=10.0):
    return ProviderConfig("standin", "opus-as-standin", exchange_dir=folder, timeout_s=timeout_s)


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(standin, "POLL_S", 0.01)
    monkeypatch.setattr(standin, "SETTLE_S", 0.05)


def play(folder, *answers):
    """Answers each request in turn. An answer is a list of blocks, or a function that writes."""

    def work():
        for n, answer in enumerate(answers, start=1):
            path = folder / f"request-{n:04d}.json"
            while not path.is_file():
                time.sleep(0.005)
            asked = json.loads(path.read_text(encoding="utf-8"))
            out = folder / asked["answer_in"]
            if callable(answer):
                answer = answer(asked, out)
            if answer is not None:
                write_atomically(out, {"request_id": asked["request_id"], "content": answer})

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    return thread


def test_a_conversation(tmp_path):
    folder = tmp_path / "exchange"
    chat = ChatSession(Registry(workspace(tmp_path / "ws"), caller="t"), make(folder))

    def build(asked, _):
        (answer,) = last_results(asked["request"]).values()
        study = answer["result"]["studies"][0]["study_id"]
        return [
            {"type": "text", "text": "Voy a construirlo."},
            {"type": "tool_use", "name": "build_model", "input": {"study_id": study}},
        ]

    thread = play(
        folder,
        [{"type": "tool_use", "name": "list_studies", "input": {}}],
        build,
        [{"type": "text", "text": "El modelo 3D y su informe están listos."}],
    )
    events = run(chat.send("hola"))
    thread.join(5)
    assert kinds(events) == [
        "tool_call",
        "tool_result",
        "assistant_text",
        "tool_call",
        "tool_result",
        "assistant_text",
        "done",
    ]
    first = json.loads((folder / "request-0001.json").read_text(encoding="utf-8"))
    assert set(first) == {"request_id", "answer_in", "request"}
    assert set(first["request"]) == {"model", "max_tokens", "system", "tools", "messages"}
    assert first["request"]["messages"] == [
        {"role": "user", "content": [{"type": "text", "text": "hola"}]}
    ]
    last = json.loads((folder / "request-0003.json").read_text(encoding="utf-8"))
    ids = [
        b["id"]
        for m in last["request"]["messages"]
        if m["role"] == "assistant"
        for b in m["content"]
        if b["type"] == "tool_use"
    ]
    assert ids == ["toolu_standin_0001_1", "toolu_standin_0002_2"]
    assert (folder / "request-0001.json").stat().st_mode & 0o777 == 0o600


def test_a_stale_answer_is_not_taken(tmp_path):
    folder = tmp_path / "x"
    folder.mkdir()
    # Left over from earlier: the numbering goes past it.
    write_atomically(folder / "response-0007.json", {"request_id": "old", "content": []})
    client = make_provider(make(folder, 0.05))
    with pytest.raises(ProviderError, match="timeout"):
        client.send(b"{}")
    assert (folder / "request-0008.expired.json").is_file()
    assert not (folder / "request-0008.json").exists()


@pytest.mark.parametrize(
    "answer",
    [
        {"request_id": "0001-other", "content": [{"type": "text", "text": "x"}]},
        {"content": [{"type": "text", "text": "x"}]},
        {"request_id": None, "content": "x"},
        {"request_id": None, "content": [{"type": "image"}]},
        {"request_id": None, "content": [{"type": "tool_use", "name": "f"}]},
        [],
    ],
)
def test_answers_of_another_form(tmp_path, answer):
    def write(asked, out):
        value = answer
        if isinstance(answer, dict) and answer.get("request_id", "") is None:
            value = {**answer, "request_id": asked["request_id"]}
        write_atomically(out, value)

    play(tmp_path, write)
    with pytest.raises(ProviderError, match="malformed_reply"):
        make_provider(make(tmp_path)).send(b"{}")


def test_an_answer_that_is_written_slowly(tmp_path):
    def write(asked, out):
        text = json.dumps(
            {"request_id": asked["request_id"], "content": [{"type": "text", "text": "Hola"}]}
        )
        out.write_text(text[:20], encoding="utf-8")
        time.sleep(0.03)
        out.write_text(text, encoding="utf-8")

    play(tmp_path, write)
    assert make_provider(make(tmp_path)).send(b"{}").text == "Hola"


def test_an_answer_that_never_becomes_json(tmp_path):
    play(tmp_path, lambda _, out: out.write_text("```json", encoding="utf-8") and None)
    with pytest.raises(ProviderError, match="malformed_reply"):
        make_provider(make(tmp_path)).send(b"{}")


def test_two_sessions_do_not_share_a_folder(tmp_path):
    first = threading.Thread(
        target=lambda: pytest.raises(ProviderError, make_provider(make(tmp_path, 0.5)).send, b"{}")
    )
    first.start()
    while not (tmp_path / "request-0001.json").exists():
        time.sleep(0.005)
    with pytest.raises(ProviderError, match="standin_busy"):
        make_provider(make(tmp_path)).send(b"{}")
    first.join()


def test_the_end_of_a_session_is_written(tmp_path):
    folder = tmp_path / "exchange"
    chat = ChatSession(Registry(workspace(tmp_path / "ws"), caller="t"), make(folder))
    thread = play(folder, [{"type": "text", "text": "Hola."}])
    turn = chat.send("hola")
    next(turn)
    assert chat.close() is False and not (folder / standin.FINISHED).exists()  # a turn is running
    list(turn)
    thread.join(5)
    assert chat.close() is True
    assert (folder / standin.FINISHED).is_file()
    # The next session in the same folder takes the marker away before anyone waits.
    with pytest.raises(ProviderError, match="timeout"):
        make_provider(make(folder, 0.05)).send(b"{}")
    assert not (folder / standin.FINISHED).exists()


def test_a_provider_without_an_end_can_be_closed(tmp_path):
    config = ProviderConfig("anthropic", "claude-opus-5-6", api_key="sk-x-0123456789")
    assert ChatSession(Registry(workspace(tmp_path / "ws"), caller="t"), config).close() is True


def test_a_folder_that_cannot_be_used(tmp_path):
    (tmp_path / "file").write_text("x")
    assert agent.test_provider(make(tmp_path / "file"))["reason"] == "exchange_failed"
    assert agent.test_provider(make(tmp_path / "new"))["ok"]


def test_a_time_out_can_be_taken_up(tmp_path):
    folder = tmp_path / "exchange"
    chat = ChatSession(Registry(workspace(tmp_path / "ws"), caller="t"), make(folder, 0.05))
    assert only(run(chat.send("hola")), "error") | {"text": None} == {
        "reason": "timeout",
        "retry": True,
        "text": None,
    }


def test_the_examples_in_the_instructions_are_valid():
    text = Path(standin.__file__).parents[1].joinpath("STANDIN.md").read_text(encoding="utf-8")
    examples = [json.loads(x) for x in re.findall(r"```json\n(.*?)```", text, re.DOTALL)]
    assert len(examples) == 2
    for example in examples:
        reply = standin._parse(json.dumps(example).encode(), example["request_id"], 1)
        assert reply.calls or reply.text
