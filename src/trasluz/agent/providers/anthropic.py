"""Anthropic Messages API with tool use, without streaming. Sources: docs/agent.md."""

from __future__ import annotations

import json
from typing import Any

from trasluz.tools import anthropic_result

from ..config import ProviderConfig, model_name
from ..messages import AssistantTurn, ProviderError, Reply, Request, ToolCall
from ._http import DEFAULT_TIMEOUT_S, counts, dump, post_json

API_VERSION = "2026-10-21"
#: The documentation's advice for requests without streaming, so that no answer takes too long.
MAX_TOKENS = 16_000
#: Kept for five minutes after the last use, which is the default (docs/agent.md).
_CACHE = {"type": "ephemeral"}
_USAGE = {
    "input": "input_tokens",  # without what came from or went into the cache
    "cache_read": "cache_read_input_tokens",
    "cache_written": "cache_creation_input_tokens",
    "output": "output_tokens",
}


def message_body(model: str, request: Request) -> dict[str, Any]:
    """The request body. The stand-in uses the same one."""
    messages = []
    for turn in request.turns:
        if isinstance(turn, AssistantTurn):
            messages.append({"role": "assistant", "content": turn.native})
            continue
        # The API wants the results before any text.
        content = [anthropic_result(i, text, turn.pictures_of(i)) for i, text in turn.results]
        content += [{"type": "text", "text": text} for text in turn.texts]
        messages.append({"role": "user", "content": content})
    return {
        "model": model,
        "max_tokens": MAX_TOKENS,
        "system": request.system,
        **({"tools": request.tools} if request.tools else {}),
        "messages": messages,
    }


def read_content(content: Any) -> tuple[str, tuple[ToolCall, ...]]:
    """The text and the tool calls of a reply. Blocks of other types are left alone."""
    if not isinstance(content, list) or not all(isinstance(b, dict) for b in content):
        raise ProviderError("malformed_reply")
    texts, calls = [], []
    for block in content:
        if block.get("type") == "text":
            if not isinstance(block.get("text"), str):
                raise ProviderError("malformed_reply")
            texts.append(block["text"])
        elif block.get("type") == "tool_use":
            identity, name, given = block.get("id"), block.get("name"), block.get("input")
            if not (isinstance(identity, str) and identity and isinstance(name, str) and name):
                raise ProviderError("malformed_reply")
            if not isinstance(given, dict):
                raise ProviderError("malformed_reply")
            calls.append(ToolCall(identity, name, json.dumps(given, ensure_ascii=False)))
    if len({c.id for c in calls}) != len(calls):
        raise ProviderError("malformed_reply")
    return "\n\n".join(t.strip() for t in texts if t.strip()), tuple(calls)


_STOPS = {
    "end_turn": "answer",
    "stop_sequence": "answer",
    "tool_use": "tools",
    "max_tokens": "cut_off",
}


class AnthropicMessages:
    tool_format = "anthropic"

    def __init__(self, config: ProviderConfig):
        self._url = f"{config.url}/v1/messages"
        self._headers = {"x-api-key": config.api_key or "", "anthropic-version": API_VERSION}
        self._model = config.model
        self._timeout_s = config.timeout_s or DEFAULT_TIMEOUT_S

    def encode(self, request: Request) -> bytes:
        body = message_body(self._model, request)
        # Two breakpoints. The one on the system prompt covers the tools and the prompt, which
        # never change in a session, so another session finds them too. The one at the top level
        # is placed by the API on the last block and moves on with the history.
        system = [{"type": "text", "text": request.system, "cache_control": _CACHE}]
        return dump({**body, "system": system, "cache_control": _CACHE})

    def send(self, body: bytes) -> Reply:
        answer, size = post_json(self._url, self._headers, body, self._timeout_s)
        reason = answer.get("stop_reason")
        if reason == "refusal":
            raise ProviderError("refusal")
        if reason == "model_context_window_exceeded":
            raise ProviderError("context_too_long")
        # "pause_turn" belongs to server tools and "schema_enforcement_failed" to strict ones.
        # Neither is used here, and an unknown reason is no licence to run a tool.
        stop = _STOPS.get(reason) if isinstance(reason, str) else None
        if stop is None:
            raise ProviderError("malformed_reply")
        text, calls = read_content(answer.get("content"))
        tokens = counts(answer.get("usage"), _USAGE)
        named = model_name(answer.get("model"))
        return Reply(stop, text, calls, answer["content"], size, tokens, named)
