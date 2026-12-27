"""OpenAI's Responses API, paid for by the ChatGPT plan of the person who signed in.

Read on 2026-12-27 below https://developers.openai.com/siwc/token-sharing-open-source :
``models-and-inference``, ``preview-limitations`` and ``errors-and-recovery``; the shapes of items and
events in the function calling guide and the API reference. No request was sent to OpenAI: the
preview may differ from its pages (docs/agent.md).
"""

from __future__ import annotations

import base64
import json
from typing import Any

from ..chatgpt_account import AccountFile
from ..config import ProviderConfig, model_name
from ..messages import AssistantTurn, ProviderError, Reply, Request, ToolCall, UserTurn
from ._http import counts, dump, exchange, failure, post_for_events

#: These models think for longer than a small one answers.
_TIMEOUT_S = 900.0
_NAMESPACE = "trasluz"
_LAST = frozenset({"response.completed", "response.failed", "response.incomplete", "error"})
_INCOMPLETE = {"max_output_tokens": "cut_off", "content_filter": "refusal"}

#: What ``errors-and-recovery`` says about a code, as a reason of ours. The rest goes by the status.
_BY_CODE = {
    "subscription_sharing_usage_limit_exceeded": "plan_limit",
    "subscription_sharing_usage_unavailable": "overloaded",
    "subscription_sharing_user_unavailable": "overloaded",
    "subscription_sharing_user_not_eligible": "plan_not_allowed",
    "subscription_sharing_route_not_supported": "plan_not_allowed",
    "subscription_sharing_unsupported_capability": "rejected_request",
    "subscription_sharing_invalid_user": "sign_in_needed",
    "context_length_exceeded": "context_too_long",
    "model_not_found": "model_not_found",
    "rate_limit_exceeded": "rate_limit",
    "server_is_overloaded": "overloaded",
}
#: What the general table of ``_http`` says of a key, said of a sign-in.
_BY_REASON = {"auth": "sign_in_needed", "permission": "plan_not_allowed"}


def _tool_fields(tools: list[dict[str, Any]]) -> dict[str, Any]:
    """The tools of the chat format as fields of the request.

    ``preview-limitations`` asks to "group function/custom tools in namespaces or supply them through
    additional_tools input items", with no example. This is the namespace object of the function
    calling guide ("Defining namespaces"). Whether a plain list is refused is not said. If the
    namespace turns out to be wrong, the other way is an item in front of ``input``:
    ``{"type": "additional_tools", "role": "developer", "tools": [function, ...]}``.
    """
    functions = [
        # Left out, ``strict`` would be tried, which makes optional arguments required.
        {"type": "function", **tool["function"], "strict": False}
        for tool in tools
    ]
    if not functions:
        return {}
    said = "Tools of this application for the study the person has open."
    group = {"type": "namespace", "name": _NAMESPACE, "description": said, "tools": functions}
    return {"tools": [group]}


def _items(turn: UserTurn) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for call_id, result in turn.results:
        output: Any = result
        if pictures := turn.pictures_of(call_id):
            output = [{"type": "input_text", "text": result}]
            for png in pictures:
                url = f"data:image/png;base64,{base64.b64encode(png).decode('ascii')}"
                output.append({"type": "input_image", "image_url": url, "detail": "auto"})
        items.append({"type": "function_call_output", "call_id": call_id, "output": output})
    if turn.texts:
        items.append({"role": "user", "content": "\n\n".join(turn.texts)})
    return items


def _explained(error: ProviderError) -> ProviderError:
    code = error.code or ""
    if code.startswith("chatpass_v2_"):
        reason = "plan_not_allowed"
    else:
        reason = _BY_CODE.get(code) or _BY_REASON.get(error.reason, error.reason)
    return ProviderError(reason, status=error.status, code=error.code)


def _failed(error: Any) -> ProviderError:
    """An error inside the stream, where there is no status to go by."""
    known = failure(500, json.dumps({"error": error}).encode())  # keeps the code if it is one
    return _explained(known)


class PlanResponses:
    #: The loop's definitions in the chat format; ``_tool_fields`` turns them round.
    tool_format = "openai"

    def __init__(self, config: ProviderConfig):
        assert config.account_file is not None
        self._account = AccountFile(config.account_file)
        self._url = f"{config.url}/responses"
        self._model = config.model
        self._timeout_s = config.timeout_s or _TIMEOUT_S

    def encode(self, request: Request) -> bytes:
        items: list[Any] = []
        for turn in request.turns:
            # With ``store`` false nothing is remembered there: every item goes back as it came.
            items += turn.native if isinstance(turn, AssistantTurn) else _items(turn)
        return dump(
            {
                "model": self._model,
                "instructions": request.system,
                "input": items,
                **_tool_fields(request.tools),
                "store": False,
                "stream": True,
            }
        )

    def send(self, body: bytes) -> Reply:
        rejected = None
        while True:
            token = self._account.access_token(rejected)
            headers = {"Authorization": f"Bearer {token}"}
            try:
                events, size = post_for_events(self._url, headers, body, self._timeout_s, _LAST)
            except ProviderError as error:
                if error.status == 401 and rejected is None:
                    rejected = token  # renewed once: it may have been withdrawn before its hour
                    continue
                raise _explained(error) from None
            return _read(events, size)


def _read(events: list[dict[str, Any]], size: int) -> Reply:
    last = events[-1]
    if last["type"] == "error":
        raise _failed({"code": last.get("code")})
    answer = last.get("response")
    if not isinstance(answer, dict):
        raise ProviderError("malformed_reply")
    stop = "answer"
    if last["type"] == "response.failed":
        raise _failed(answer.get("error"))
    if last["type"] == "response.incomplete":
        details = answer.get("incomplete_details")
        why = _INCOMPLETE.get(details.get("reason")) if isinstance(details, dict) else None
        if why != "cut_off":
            raise ProviderError(why or "malformed_reply")
        stop = why
    # The items one by one are the same as the list at the end, and are there if that is empty.
    items = answer.get("output") or [
        e.get("item") for e in events if e["type"] == "response.output_item.done"
    ]
    if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
        raise ProviderError("malformed_reply")
    calls = tuple(_call(i) for i in items if i.get("type") == "function_call")
    if len({c.id for c in calls}) != len(calls):
        raise ProviderError("malformed_reply")
    text = "".join(_text(i) for i in items if i.get("type") == "message").strip()
    if calls and stop == "answer":
        stop = "tools"
    tokens = counts(answer.get("usage"), {"input": "input_tokens", "output": "output_tokens"})
    return Reply(stop, text, calls, items, size, tokens, model_name(answer.get("model")))  # type: ignore[arg-type]


def _call(item: dict[str, Any]) -> ToolCall:
    identity, name, arguments = (item.get(k) for k in ("call_id", "name", "arguments"))
    ours = item.get("namespace") in (None, _NAMESPACE)
    if not ours or not all(isinstance(x, str) for x in (identity, name, arguments)):
        raise ProviderError("malformed_reply")
    if not identity or not name:
        raise ProviderError("malformed_reply")
    return ToolCall(identity, name, arguments)


def _text(message: dict[str, Any]) -> str:
    parts = message.get("content")
    if not isinstance(parts, list) or not all(isinstance(p, dict) for p in parts):
        raise ProviderError("malformed_reply")
    if any(p.get("type") == "refusal" for p in parts):
        raise ProviderError("refusal")
    texts = [p.get("text") for p in parts if p.get("type") == "output_text"]
    if not all(isinstance(t, str) for t in texts):
        raise ProviderError("malformed_reply")
    return "".join(texts) + "\n\n"


def list_models(config: ProviderConfig) -> list[dict[str, str]]:
    """``GET /v1/models`` with the person's token: the entries meant for display."""
    assert config.account_file is not None
    token = AccountFile(config.account_file).access_token()
    headers = {"Authorization": f"Bearer {token}"}
    status, _, data = exchange("GET", f"{config.url}/models", headers, None, 30.0)
    if status != 200:
        raise _explained(failure(status, data))
    try:
        given = json.loads(data)["models"]
        listed = [m for m in given if m["visibility"] == "list" and model_name(m["slug"])]
        return [{"slug": m["slug"], "display_name": str(m["display_name"])[:80]} for m in listed]
    except (ValueError, KeyError, TypeError, RecursionError):
        raise ProviderError("malformed_reply") from None
