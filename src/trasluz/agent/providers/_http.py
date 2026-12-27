"""The requests to a provider, with the standard library.

``http.client`` and not ``urllib.request``: it follows no redirect, which would carry the key to
another host, and it reads no proxy setting from the environment.
"""

from __future__ import annotations

import http.client
import json
import re
import ssl
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

from ..messages import ProviderError

MAX_RESPONSE_BYTES = 10_000_000
#: A stream repeats every word of the answer in small events, with a frame around each.
MAX_STREAM_BYTES = 100_000_000
ATTEMPTS = 3
#: A longer wait is left to the person.
MAX_WAIT_S = 20.0
DEFAULT_TIMEOUT_S = 300.0

_BY_STATUS = {
    400: "rejected_request",
    401: "auth",
    402: "billing",
    403: "permission",
    404: "model_not_found",
    408: "timeout",
    409: "provider_error",
    413: "context_too_long",
    422: "rejected_request",
    429: "rate_limit",
    503: "overloaded",
    504: "timeout",
    529: "overloaded",
}
_CODE = re.compile(r"[a-z][a-z_]{0,59}|chatpass_v2_[a-z_]{1,40}")
_SPENT = re.compile(
    r"credit_balance_exhausted|insufficient_quota|billing_error|enforced_spend_limit_reached"
    r"|[a-z_]*(?:spend|usage)_limit_exceeded"
)
#: Providers without a code for this say it in words. If the words change, the reason becomes
#: "rejected_request", which the loop treats the same way.
_TOO_LONG = re.compile(
    r"prompt is too long|maximum context length|context length exceeded", re.IGNORECASE
)


def _codes(body: bytes) -> tuple[list[str], str]:
    """The machine-readable codes of an error body, the most specific first, and its sentence."""
    try:
        error = json.loads(body)["error"]
        if not isinstance(error, dict):
            return [], ""
    except (ValueError, KeyError, TypeError, RecursionError):
        return [], ""
    details = error.get("details")
    found = [
        details.get("error_code") if isinstance(details, dict) else None,
        error.get("code"),
        error.get("type"),
    ]
    message = error.get("message")
    codes = [c for c in found if isinstance(c, str) and _CODE.fullmatch(c)]
    return codes, message if isinstance(message, str) else ""


def failure(status: int, body: bytes) -> ProviderError:
    codes, message = _codes(body)
    # A redirect is not followed: it means that the address is not the right one.
    moved = 300 <= status < 400
    reason = "model_not_found" if moved else _BY_STATUS.get(status, "provider_error")
    if any(_SPENT.fullmatch(c) for c in codes):
        reason = "billing"
    elif status == 400 and ("context_length_exceeded" in codes or _TOO_LONG.search(message)):
        reason = "context_too_long"
    elif "timeout_error" in codes:
        reason = "timeout"
    return ProviderError(reason, status=status, code=codes[0] if codes else None)


def _once[T](
    method: str,
    url: str,
    headers: dict[str, str],
    body: bytes | None,
    timeout_s: float,
    read: Callable[[http.client.HTTPResponse, float], T],
) -> tuple[int, http.client.HTTPMessage, T]:
    """``read`` gets the answer and the moment at which it has to be complete."""
    parts = urlsplit(url)
    if parts.scheme == "https":
        connection: http.client.HTTPConnection = http.client.HTTPSConnection(
            parts.hostname, parts.port, timeout=timeout_s, context=ssl.create_default_context()
        )
    else:
        connection = http.client.HTTPConnection(parts.hostname, parts.port, timeout=timeout_s)
    deadline = time.monotonic() + timeout_s
    try:
        connection.request(method, parts.path, body=body, headers=headers)
        response = connection.getresponse()
        return response.status, response.headers, read(response, deadline)
    except TimeoutError:
        raise ProviderError("timeout") from None
    except (OSError, http.client.HTTPException, ValueError):
        raise ProviderError("unreachable") from None
    finally:
        connection.close()


def _whole(response: http.client.HTTPResponse, deadline: float) -> bytes:
    chunks, size = [], 0
    while chunk := response.read1(65_536):
        chunks.append(chunk)
        size += len(chunk)
        if size > MAX_RESPONSE_BYTES:
            raise ProviderError("malformed_reply")
        if time.monotonic() > deadline:
            raise ProviderError("timeout")
    return b"".join(chunks)


def _wait(headers: http.client.HTTPMessage, attempt: int) -> float:
    try:
        return max(0.0, float(headers.get("retry-after", "")))
    except ValueError:  # absent, or given as a date
        return 0.5 * 4**attempt


def _object(data: bytes) -> dict[str, Any]:
    try:
        value = json.loads(data)
    except (ValueError, RecursionError):
        raise ProviderError("malformed_reply") from None
    if not isinstance(value, dict):
        raise ProviderError("malformed_reply")
    return value


def _post[T](
    url: str,
    headers: dict[str, str],
    body: bytes,
    timeout_s: float,
    sleep: Callable[[float], None],
    read: Callable[[http.client.HTTPResponse, float], T],
) -> T:
    """What ``read`` made of a 200 answer. Raises :class:`ProviderError` only.

    A rate limit or an overload is tried again; a timeout is not, because the provider may have
    done and billed the work.
    """
    headers = {"Content-Type": "application/json", "User-Agent": "trasluz", **headers}

    def either(response: http.client.HTTPResponse, deadline: float) -> tuple[T | None, bytes]:
        if response.status == 200:
            return read(response, deadline), b""
        return None, _whole(response, deadline)

    for attempt in range(ATTEMPTS):
        status, got, (answer, refused) = _once("POST", url, headers, body, timeout_s, either)
        if status == 200:
            return answer  # type: ignore[return-value]
        error = failure(status, refused)
        wait = _wait(got, attempt)
        passing = error.reason in ("rate_limit", "overloaded")
        if (
            not passing
            or attempt == ATTEMPTS - 1
            or wait > MAX_WAIT_S
            or got.get("x-should-retry") == "false"
        ):
            raise error
        sleep(wait)
    raise AssertionError("unreachable")


def post_json(
    url: str,
    headers: dict[str, str],
    body: bytes,
    timeout_s: float,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[dict[str, Any], int]:
    """The JSON object of a 200 answer and its size. Raises :class:`ProviderError` only."""
    data = _post(url, {"Accept": "application/json", **headers}, body, timeout_s, sleep, _whole)
    return _object(data), len(data)


def post_for_events(
    url: str,
    headers: dict[str, str],
    body: bytes,
    timeout_s: float,
    last: frozenset[str],
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[list[dict[str, Any]], int]:
    """The server-sent events of a 200 answer, up to the first whose ``type`` is in ``last``, and
    the size of what was read. Without such an event the answer is not whole: ``malformed_reply``.

    Events that end in ``.delta`` are left out: what they hold comes again in a later one.
    """

    def read(response: http.client.HTTPResponse, deadline: float) -> tuple[list[dict], int]:
        events, data, size = [], [], 0
        while line := response.readline(MAX_RESPONSE_BYTES):
            size += len(line)
            if size > MAX_STREAM_BYTES:
                break
            if time.monotonic() > deadline:
                raise ProviderError("timeout")
            line = line.rstrip(b"\r\n")
            if line.startswith(b"data:"):
                data.append(line[5:])
            elif not line and data:
                event, data = _object(b"\n".join(data)), []
                kind = str(event.get("type"))
                if not kind.endswith(".delta"):
                    events.append(event)
                if kind in last:
                    return events, size
        raise ProviderError("malformed_reply")

    return _post(url, {"Accept": "text/event-stream", **headers}, body, timeout_s, sleep, read)


def exchange(
    method: str, url: str, headers: dict[str, str], body: bytes | None, timeout_s: float
) -> tuple[int, http.client.HTTPMessage, bytes]:
    """One request, once, whatever the status of the answer. For what is no question to a model:
    signing in, and the list of models."""
    headers = {"Accept": "application/json", "User-Agent": "trasluz", **headers}
    return _once(method, url, headers, body, timeout_s, _whole)


def counts(usage: Any, names: dict[str, str]) -> dict[str, int]:
    """The token counts that are there and are numbers, under common names."""
    if not isinstance(usage, dict):
        return {}
    return {
        ours: usage[theirs]
        for ours, theirs in names.items()
        if isinstance(usage.get(theirs), int) and not isinstance(usage[theirs], bool)
    }


def dump(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()
