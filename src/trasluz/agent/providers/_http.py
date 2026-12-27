"""One JSON POST with the standard library.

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
_CODE = re.compile(r"[a-z][a-z_]{0,59}")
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


def _once(
    url: str, headers: dict[str, str], body: bytes, timeout_s: float
) -> tuple[int, http.client.HTTPMessage, bytes]:
    parts = urlsplit(url)
    if parts.scheme == "https":
        connection: http.client.HTTPConnection = http.client.HTTPSConnection(
            parts.hostname, parts.port, timeout=timeout_s, context=ssl.create_default_context()
        )
    else:
        connection = http.client.HTTPConnection(parts.hostname, parts.port, timeout=timeout_s)
    deadline = time.monotonic() + timeout_s
    try:
        connection.request("POST", parts.path, body=body, headers=headers)
        response = connection.getresponse()
        chunks, size = [], 0
        while chunk := response.read1(65_536):
            chunks.append(chunk)
            size += len(chunk)
            if size > MAX_RESPONSE_BYTES:
                raise ProviderError("malformed_reply")
            if time.monotonic() > deadline:
                raise ProviderError("timeout")
        return response.status, response.headers, b"".join(chunks)
    finally:
        connection.close()


def _wait(headers: http.client.HTTPMessage, attempt: int) -> float:
    try:
        return max(0.0, float(headers.get("retry-after", "")))
    except ValueError:  # absent, or given as a date
        return 0.5 * 4**attempt


def post_json(
    url: str,
    headers: dict[str, str],
    body: bytes,
    timeout_s: float,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[dict[str, Any], int]:
    """The JSON object of a 200 answer and its size. Raises :class:`ProviderError` only.

    A rate limit or an overload is tried again; a timeout is not, because the provider may have
    done and billed the work.
    """
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "trasluz",
        **headers,
    }
    for attempt in range(ATTEMPTS):
        try:
            status, got, data = _once(url, headers, body, timeout_s)
        except ProviderError:
            raise
        except TimeoutError:
            raise ProviderError("timeout") from None
        except (OSError, http.client.HTTPException, ValueError):
            raise ProviderError("unreachable") from None
        if status == 200:
            try:
                answer = json.loads(data)
            except (ValueError, RecursionError):
                raise ProviderError("malformed_reply") from None
            if not isinstance(answer, dict):
                raise ProviderError("malformed_reply")
            return answer, len(data)
        error = failure(status, data)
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
