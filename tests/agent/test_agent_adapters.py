"""The two HTTP adapters against a server on this machine that answers in the documented shapes.

The bodies below are written from the pages listed in docs/agent.md, read on 2026-12-27. No
provider was called, so these tests show that the adapters fit the documentation, not the service.
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from agent_helpers import KEY, kinds, only, run, workspace

from trasluz import agent
from trasluz.agent import DEFAULT_MODELS, REASONS, ChatSession, ProviderConfig
from trasluz.agent.messages import AssistantTurn, ProviderError, Request, UserTurn
from trasluz.agent.providers import _http, make_provider
from trasluz.tools import Registry

THINKING = {"type": "thinking", "thinking": "", "signature": "c2lnbmVk"}
TOOL_USE = {"type": "tool_use", "id": "toolu_01A", "name": "list_studies", "input": {}}


def claude(content, stop="end_turn", **more):
    return {
        "id": "msg_01",
        "type": "message",
        "role": "assistant",
        "model": "claude-opus-5-6",
        "content": content,
        "stop_reason": stop,
        "stop_sequence": None,
        "usage": {"input_tokens": 12, "output_tokens": 6, "cache_read_input_tokens": 0},
        **more,
    }


def completion(message, finish="stop"):
    return {
        "id": "chatcmpl-1",
        "object": "chat.completion",
        "created": 1,
        "model": "m",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "refusal": None, "annotations": [], **message},
                "logprobs": None,
                "finish_reason": finish,
            }
        ],
        "usage": {"prompt_tokens": 12, "completion_tokens": 6, "total_tokens": 18},
    }


def function_call(identity="call_1", name="list_studies", arguments="{}"):
    return {
        "id": identity,
        "type": "function",
        "function": {"name": name, "arguments": arguments},
    }


@pytest.fixture
def server():
    """Answers from ``server.answers`` (status, body, headers) and records the requests."""

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            self.server.seen.append((self.path, dict(self.headers), json.loads(body)))
            status, answer, headers = (*self.server.answers.pop(0), {})[:3]
            data = answer if isinstance(answer, bytes) else json.dumps(answer).encode()
            self.send_response(status)
            for name, value in headers.items():
                self.send_header(name, value)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as http:
        http.answers, http.seen = [], []
        http.url = f"http://127.0.0.1:{http.server_address[1]}"
        threading.Thread(target=http.serve_forever, daemon=True).start()
        yield http
        http.shutdown()


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    waits = []
    monkeypatch.setattr(_http.post_json, "__defaults__", (waits.append,))
    return waits


def config(server, kind="anthropic", model=None, **more):
    model = model or (DEFAULT_MODELS[kind] or ("local-model",))[0]
    return ProviderConfig(kind, model, api_key=KEY, base_url=server.url, **more)


def test_a_conversation_in_the_messages_format(server, tmp_path):
    server.answers = [
        (200, claude([THINKING, {"type": "text", "text": "Miro."}, TOOL_USE], "tool_use")),
        (200, claude([{"type": "text", "text": "Hay un estudio."}])),
    ]
    registry = Registry(workspace(tmp_path / "ws"), caller="t")
    chat = ChatSession(registry, config(server))
    events = run(chat.send("hola"))
    assert kinds(events) == ["assistant_text", "tool_call", "tool_result", "assistant_text", "done"]
    assert [e.data["final"] for e in events if e.kind == "assistant_text"] == [False, True]

    path, headers, first = server.seen[0]
    assert path == "/v1/messages"
    assert headers["x-api-key"] == KEY and headers["anthropic-version"] == "2026-10-21"
    assert "Authorization" not in headers
    assert set(first) == {"model", "max_tokens", "system", "tools", "messages", "cache_control"}
    # Automatic caching, and one breakpoint of our own behind the tools and the system prompt.
    assert first["cache_control"] == {"type": "ephemeral"}
    (system,) = first["system"]
    assert set(system) == {"type", "text", "cache_control"} and system["type"] == "text"
    assert system["cache_control"] == {"type": "ephemeral"}
    assert not any("cache_control" in t for t in first["tools"])
    # Parameters that this API version or the current models refuse.
    assert not {"temperature", "top_p", "top_k", "tool_choice", "thinking"} & set(first)
    assert set(first["tools"][0]) == {"name", "description", "input_schema"}

    second = server.seen[1][2]["messages"]
    assert second[1] == {
        "role": "assistant",
        "content": [THINKING, {"type": "text", "text": "Miro."}, TOOL_USE],
    }
    (result,) = second[2]["content"]
    assert set(result) == {"type", "tool_use_id", "content", "is_error"}
    assert result["tool_use_id"] == "toolu_01A" and json.loads(result["content"])["ok"]


def test_what_came_from_the_cache_is_counted(server):
    usage = {
        "input_tokens": 12,
        "output_tokens": 6,
        "cache_read_input_tokens": 9_000,
        "cache_creation_input_tokens": 700,
    }
    server.answers = [(200, claude([{"type": "text", "text": "Hola"}], usage=usage))]
    reply = make_provider(config(server)).send(b"{}")
    assert reply.tokens == {"input": 12, "output": 6, "cache_read": 9_000, "cache_written": 700}


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        (claude([], "refusal", stop_details={"type": "refusal", "category": None}), "refusal"),
        (claude([], "model_context_window_exceeded"), "context_too_long"),
        (claude([TOOL_USE], "schema_enforcement_failed"), "malformed_reply"),
        (claude([], "pause_turn"), "malformed_reply"),
        (claude([], None), "malformed_reply"),
        (claude("text"), "malformed_reply"),
        (claude([{**TOOL_USE, "id": None}], "tool_use"), "malformed_reply"),
        (claude([{**TOOL_USE, "input": "{}"}], "tool_use"), "malformed_reply"),
        (claude([TOOL_USE, TOOL_USE], "tool_use"), "malformed_reply"),
        ([1], "malformed_reply"),
        (b"<html>", "malformed_reply"),
    ],
)
def test_messages_replies_that_are_no_answer(server, answer, reason):
    server.answers = [(200, answer)]
    client = make_provider(config(server))
    with pytest.raises(ProviderError) as caught:
        client.send(b"{}")
    assert caught.value.reason == reason


REQUEST = Request(
    "Rules.",
    [{"type": "function", "function": {"name": "f", "description": "d", "parameters": {}}}],
    (
        UserTurn(texts=("hola",)),
        AssistantTurn({"role": "assistant", "content": None, "tool_calls": [function_call()]}),
        UserTurn(results=(("call_1", '{"ok":true}'), ("call_2", '{"ok":true}')), texts=("y",)),
    ),
)


@pytest.mark.parametrize(
    ("kind", "role", "extra"),
    [
        (
            "openai",
            "developer",
            {"max_completion_tokens": 16_000, "reasoning_effort": "none", "store": False},
        ),
        ("deepseek", "system", {"max_tokens": 32_000}),
        ("openai_compatible", "system", {}),
    ],
)
def test_the_chat_completions_request(server, kind, role, extra):
    body = json.loads(make_provider(config(server, kind)).encode(REQUEST))
    assert [m["role"] for m in body["messages"]] == [
        role,
        "user",
        "assistant",
        "tool",
        "tool",
        "user",
    ]
    assert body["messages"][3] == {
        "role": "tool",
        "tool_call_id": "call_1",
        "content": '{"ok":true}',
    }
    rest = {k: v for k, v in body.items() if k not in ("model", "messages", "tools")}
    assert rest == extra


def test_a_conversation_in_the_chat_completions_format(server, tmp_path):
    called = {"content": "", "reasoning_content": "hm", "tool_calls": [function_call()]}
    server.answers = [
        (200, completion(called, "tool_calls")),
        (200, completion({"content": "Hay un estudio."})),
    ]
    registry = Registry(workspace(tmp_path / "ws"), caller="t")
    chat = ChatSession(registry, config(server, "deepseek"))
    assert kinds(run(chat.send("hola"))) == ["tool_call", "tool_result", "assistant_text", "done"]
    path, headers, _ = server.seen[0]
    assert path == "/chat/completions" and headers["Authorization"] == f"Bearer {KEY}"
    # Only fields of a request message go back, and DeepSeek's reasoning is among them.
    assert server.seen[1][2]["messages"][2] == {"role": "assistant", **called}


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        (completion({"content": None, "refusal": "No."}), "refusal"),
        (completion({"content": ""}, "content_filter"), "refusal"),
        (completion({"content": ""}, "insufficient_system_resource"), "overloaded"),
        (completion({"content": ""}, "aborted"), "malformed_reply"),
        (completion({"content": [1]}), "malformed_reply"),
        (completion({"tool_calls": [{"id": "x"}]}, "tool_calls"), "malformed_reply"),
        (completion({"tool_calls": [function_call(None)]}, "tool_calls"), "malformed_reply"),
        (completion({"tool_calls": [function_call()] * 2}, "tool_calls"), "malformed_reply"),
        ({"choices": []}, "malformed_reply"),
        ({}, "malformed_reply"),
    ],
)
def test_chat_completions_replies_that_are_no_answer(server, answer, reason):
    server.answers = [(200, answer)]
    client = make_provider(config(server, "openai"))
    with pytest.raises(ProviderError) as caught:
        client.send(b"{}")
    assert caught.value.reason == reason


def test_a_local_server_that_says_stop_when_it_calls_a_tool(server):
    call = function_call(arguments={"page": 1})
    server.answers = [(200, completion({"content": None, "tool_calls": [call]}))]
    reply = make_provider(config(server, "openai_compatible")).send(b"{}")
    assert reply.stop == "tools" and json.loads(reply.calls[0].arguments) == {"page": 1}


def error(kind, message="x", **more):
    return {"type": "error", "error": {"type": kind, "message": message, **more}}


SPENT = {"error_code": "enforced_spend_limit_reached"}


@pytest.mark.parametrize(
    ("status", "body", "reason", "attempts"),
    [
        (400, error("invalid_request_error"), "rejected_request", 1),
        (400, error("invalid_request_error", "prompt is too long: 9 > 8"), "context_too_long", 1),
        (
            400,
            {"error": {"code": "context_length_exceeded", "type": "invalid_request_error"}},
            "context_too_long",
            1,
        ),
        (401, error("authentication_error"), "auth", 1),
        (402, error("billing_error"), "billing", 1),
        (403, error("permission_error"), "permission", 1),
        (404, error("not_found_error"), "model_not_found", 1),
        (302, b"", "model_not_found", 1),
        (413, error("request_too_large"), "context_too_long", 1),
        (422, {"error": {"message": "x"}}, "rejected_request", 1),
        (429, error("rate_limit_error"), "rate_limit", 3),
        (429, error("rate_limit_error", details=SPENT), "billing", 1),
        (429, {"error": {"code": "credit_balance_exhausted"}}, "billing", 1),
        (429, {"error": {"code": None, "type": "insufficient_quota"}}, "billing", 1),
        (500, error("api_error"), "provider_error", 1),
        (500, error("timeout_error"), "timeout", 1),
        (500, b"not json", "provider_error", 1),
        (503, {"error": "busy"}, "overloaded", 3),
        (504, error("timeout_error"), "timeout", 1),
        (529, error("overloaded_error"), "overloaded", 3),
    ],
)
def test_http_errors(server, status, body, reason, attempts):
    server.answers = [(status, body, {"Location": "http://127.0.0.1:9/"})] * attempts
    client = make_provider(config(server))
    with pytest.raises(ProviderError) as caught:
        client.send(b"{}")
    assert (caught.value.reason, caught.value.status) == (reason, status)
    assert reason in REASONS and len(server.seen) == attempts


def test_a_rate_limit_that_passes(server, no_waiting):
    limited = (429, error("rate_limit_error"), {"retry-after": "3"})
    server.answers = [limited, (529, b""), (200, claude([{"type": "text", "text": "ok"}]))]
    assert make_provider(config(server)).send(b"{}").text == "ok"
    assert no_waiting == [3.0, 2.0]


@pytest.mark.parametrize("headers", [{"retry-after": "3600"}, {"x-should-retry": "false"}])
def test_a_wait_that_is_left_to_the_person(server, no_waiting, headers):
    server.answers = [(429, error("rate_limit_error"), headers)]
    with pytest.raises(ProviderError, match="rate_limit"):
        make_provider(config(server)).send(b"{}")
    assert no_waiting == []


def test_no_server_and_a_slow_server(server):
    with pytest.raises(ProviderError, match="unreachable"):
        make_provider(
            ProviderConfig("anthropic", "m", api_key=KEY, base_url="http://127.0.0.1:1")
        ).send(b"{}")
    held = threading.Event()

    class Slow(list):
        def pop(self, _):
            held.wait(5)
            return 200, {}

    server.answers = Slow()
    with pytest.raises(ProviderError, match="timeout"):
        make_provider(config(server, timeout_s=0.2)).send(b"{}")
    held.set()


def test_models_that_take_tools_only_elsewhere_are_not_asked(server):
    result = agent.test_provider(config(server, "openai", "gpt-6.2-sol"))
    assert result["reason"] == "model_needs_other_api" and server.seen == []


def test_test_provider(server):
    server.answers = [(200, claude([{"type": "text", "text": "OK"}])), (401, error("bad", KEY))]
    assert agent.test_provider(config(server)) == {
        "ok": True,
        "detail": "The model answered and accepts tools.",
        "reason": "ok",
    }
    assert [t["name"] for t in server.seen[0][2]["tools"]] == ["ping"]
    failed = agent.test_provider(config(server))
    assert not failed["ok"] and failed["reason"] == "auth" and KEY not in json.dumps(failed)
    server.answers = [(200, completion({"content": "OK"}))]
    assert agent.test_provider(config(server, "openai"))["ok"]


@pytest.mark.parametrize(
    "bad",
    [
        {"kind": "other"},
        {"model": ""},
        {"model": "a b"},
        {"api_key": None},
        {"api_key": f"{KEY}\n"},
        {"api_key": f" {KEY}"},
        {"kind": "openai_compatible"},
        {"base_url": "http://api.example.com"},
        {"base_url": "http://169.254.169.254"},
        {"base_url": "ftp://localhost"},
        {"base_url": f"https://u:{KEY}@example.com"},
        {"base_url": f"https://example.com/?key={KEY}"},
        {"base_url": "https://example.com:port"},
        {"kind": "standin", "api_key": None},
        {"exchange_dir": "/x"},
        {"timeout_s": 0},
    ],
)
def test_settings_that_cannot_work(bad):
    with pytest.raises(ValueError) as caught:
        ProviderConfig(**{"kind": "anthropic", "model": "m", "api_key": KEY, **bad})
    assert KEY not in str(caught.value)


@pytest.mark.parametrize(
    "url", ["http://localhost:11434/v1", "http://192.168.1.5/v1", "http://ollama:11434/v1"]
)
def test_a_model_in_the_local_network_needs_no_key(url):
    assert ProviderConfig("openai_compatible", "qwen3:8b", base_url=url).url == url


def test_only_one_error_event_per_failure(server, tmp_path):
    server.answers = [(401, error("authentication_error"))]
    chat = ChatSession(Registry(workspace(tmp_path / "ws"), caller="t"), config(server))
    assert only(run(chat.send("hola")), "error")["code"] == "authentication_error"


@pytest.mark.parametrize(
    ("said", "kept"),
    [
        ("claude-opus-5-6", "claude-opus-5-6"),
        ("org/model:4bit", "org/model:4bit"),
        ("/home/someone/models/x.gguf", None),
        ("http://192.168.0.9:8000/x", None),
        ("192.168.0.9/x", None),
        ("a name with spaces", None),
        ({"id": "x"}, None),
        (None, None),
    ],
)
def test_the_name_a_provider_answers_with_is_kept_only_if_it_is_a_name(server, said, kept):
    request = Request("rules", [], (UserTurn(texts=("hola",)),))
    for kind, answer in (
        ("anthropic", claude([{"type": "text", "text": "x"}], model=said)),
        ("openai_compatible", completion({"content": "x"}) | {"model": said}),
    ):
        server.answers = [(200, answer)]
        client = make_provider(config(server, kind))
        assert client.send(client.encode(request)).model == kept
