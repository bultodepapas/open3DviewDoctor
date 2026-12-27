"""The tools as data for the two function-calling formats. No network, no vendor package.

Shapes checked on 2026-12-26:
- Anthropic: https://platform.claude.com/docs/en/agents-and-tools/tool-use/define-tools and
  https://platform.claude.com/docs/en/agents-and-tools/tool-use/handle-tool-calls
- OpenAI chat completions:
  https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create
- DeepSeek, same shape: https://api-docs.deepseek.com/api/create-chat-completion

Whoever connects a provider sends the definitions, runs ``registry.dispatch(name, arguments_json)``
for each tool call and returns the text with one of the two result helpers.
"""

from __future__ import annotations

import json
from typing import Any

from .registry import Registry
from .schemas import json_schema


def anthropic_tools(registry: Registry) -> list[dict[str, Any]]:
    """For ``tools`` of the Messages API."""
    return [
        {
            "name": t.name,
            "description": t.description,
            "input_schema": json_schema(t.input, "validation"),
        }
        for t in registry.specs()
    ]


def openai_tools(registry: Registry) -> list[dict[str, Any]]:
    """For ``tools`` of a chat completions endpoint (OpenAI, DeepSeek, local servers).

    ``strict`` is left out: strict mode wants every field to be required, and the optional
    arguments here are optional. The registry validates every call in any case.
    """
    return [
        {
            "type": "function",
            "function": {
                "name": t.name,
                "description": t.description,
                "parameters": json_schema(t.input, "validation"),
            },
        }
        for t in registry.specs()
    ]


def anthropic_result(tool_use_id: str, result_json: str) -> dict[str, Any]:
    """The ``tool_result`` block for the text that ``dispatch`` returned."""
    return {
        "type": "tool_result",
        "tool_use_id": tool_use_id,
        "content": result_json,
        "is_error": not json.loads(result_json)["ok"],
    }


def openai_result(tool_call_id: str, result_json: str) -> dict[str, Any]:
    """The ``tool`` message for the text that ``dispatch`` returned."""
    return {"role": "tool", "tool_call_id": tool_call_id, "content": result_json}
