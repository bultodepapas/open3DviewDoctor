"""Chat Completions with function calling, without streaming: OpenAI, DeepSeek and servers that
speak the same format. Sources: docs/agent.md."""

from __future__ import annotations

import json
from typing import Any

from trasluz.tools import openai_pictures, openai_result

from ..config import ProviderConfig, model_name
from ..messages import AssistantTurn, ProviderError, Reply, Request, ToolCall
from ._http import DEFAULT_TIMEOUT_S, counts, dump, post_json

#: OpenAI's page of each model, 2026-12-27: these take tools only through the Responses API, or
#: refuse ``reasoning_effort`` "none", without which Chat Completions accepts no tools.
NEEDS_RESPONSES_API = frozenset(
    {"gpt-6.3-astra", "gpt-6.2-sol", "gpt-6.1-terra", "gpt-6-astra", "gpt-6.1-sol"}
)
_STOPS = {"stop": "answer", "tool_calls": "tools", "length": "cut_off"}

#: What differs between the services: the role of the rules, and extra fields.
_OPENAI: dict[str, Any] = {
    "max_completion_tokens": 16_000,
    "reasoning_effort": "none",
    "store": False,
}
#: Its thinking counts towards the limit, so the limit is higher.
_DEEPSEEK: dict[str, Any] = {"max_tokens": 32_000}


def _read_calls(message: dict[str, Any]) -> tuple[ToolCall, ...]:
    given = message.get("tool_calls") or []
    if not isinstance(given, list):
        raise ProviderError("malformed_reply")
    calls = []
    for item in given:
        function = item.get("function") if isinstance(item, dict) else None
        if not isinstance(function, dict):
            raise ProviderError("malformed_reply")
        identity, name, arguments = item.get("id"), function.get("name"), function.get("arguments")
        if isinstance(arguments, dict):  # some local servers
            arguments = json.dumps(arguments, ensure_ascii=False)
        if not all(isinstance(x, str) for x in (identity, name, arguments)):
            raise ProviderError("malformed_reply")
        if not identity or not name:
            raise ProviderError("malformed_reply")
        calls.append(ToolCall(identity, name, arguments))
    if len({c.id for c in calls}) != len(calls):
        raise ProviderError("malformed_reply")
    return tuple(calls)


def _native(message: dict[str, Any], calls: tuple[ToolCall, ...]) -> dict[str, Any]:
    """The assistant message as it goes back: only fields that a request may hold."""
    native: dict[str, Any] = {"role": "assistant", "content": message.get("content")}
    if calls:
        native["tool_calls"] = [
            {
                "id": c.id,
                "type": "function",
                "function": {"name": c.name, "arguments": c.arguments},
            }
            for c in calls
        ]
    # DeepSeek answers 400 when a request with tools leaves it out.
    if isinstance(message.get("reasoning_content"), str):
        native["reasoning_content"] = message["reasoning_content"]
    return native


class ChatCompletions:
    tool_format = "openai"

    def __init__(self, config: ProviderConfig):
        self._url = f"{config.url}/chat/completions"
        self._headers = {"Authorization": f"Bearer {config.api_key}"} if config.api_key else {}
        self._model = config.model
        self._timeout_s = config.timeout_s or DEFAULT_TIMEOUT_S
        self._role = "developer" if config.kind == "openai" else "system"
        self._extra = {"openai": _OPENAI, "deepseek": _DEEPSEEK}.get(config.kind, {})
        self._unusable = config.kind == "openai" and config.model in NEEDS_RESPONSES_API

    def encode(self, request: Request) -> bytes:
        messages: list[dict[str, Any]] = [{"role": self._role, "content": request.system}]
        for turn in request.turns:
            if isinstance(turn, AssistantTurn):
                messages.append(turn.native)
                continue
            messages += [openai_result(i, text) for i, text in turn.results]
            text = "\n\n".join(turn.texts)
            if turn.pictures:
                parts = openai_pictures([png for _, png in turn.pictures])
                parts += [{"type": "text", "text": text}] if text else []
                messages.append({"role": "user", "content": parts})
            elif text:
                messages.append({"role": "user", "content": text})
        tools = {"tools": request.tools} if request.tools else {}
        return dump({"model": self._model, "messages": messages, **tools, **self._extra})

    def send(self, body: bytes) -> Reply:
        if self._unusable:
            raise ProviderError("model_needs_other_api")
        answer, size = post_json(self._url, self._headers, body, self._timeout_s)
        choices = answer.get("choices")
        choice = choices[0] if isinstance(choices, list) and choices else None
        message = choice.get("message") if isinstance(choice, dict) else None
        if not isinstance(message, dict):
            raise ProviderError("malformed_reply")
        reason = choice.get("finish_reason")
        if reason == "content_filter" or message.get("refusal"):
            raise ProviderError("refusal")
        if reason == "insufficient_system_resource":  # DeepSeek
            raise ProviderError("overloaded")
        stop = _STOPS.get(reason) if isinstance(reason, str) else None
        text = message.get("content")
        if stop is None or not (text is None or isinstance(text, str)):
            raise ProviderError("malformed_reply")
        calls = _read_calls(message)
        if calls and stop == "answer":
            stop = "tools"  # some local servers say "stop" when they call a tool
        tokens = counts(
            answer.get("usage"), {"input": "prompt_tokens", "output": "completion_tokens"}
        )
        native, named = _native(message, calls), model_name(answer.get("model"))
        return Reply(stop, (text or "").strip(), calls, native, size, tokens, named)
