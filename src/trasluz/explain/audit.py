"""Append-only record of every exchange. For an external provider it is the record of
what left the server, so the request is written before it is handed over."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .checker import Verdict
from .provider import ExplainRequest


def _append(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n"
    descriptor = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    with os.fdopen(descriptor, "ab") as f:
        f.write(line.encode())
        f.flush()
        os.fsync(f.fileno())


def _common(event: str, request: ExplainRequest, provider: str, external: bool) -> dict[str, Any]:
    return {
        "event": event,
        "time": datetime.now(UTC).isoformat(timespec="milliseconds"),
        "provider": provider,
        "external": external,
        "request_id": request.request_id,
        "prompt_version": request.prompt_version,
        "content_level": request.facts.content_level,
    }


def log_request(path: Path, request: ExplainRequest, provider: str, external: bool) -> None:
    record = _common("request", request, provider, external)
    _append(path, record | {"payload": request.model_dump(mode="json")})


def log_response(
    path: Path,
    request: ExplainRequest,
    provider: str,
    external: bool,
    *,
    model: str | None,
    response: Any,
    verdict: Verdict,
) -> None:
    """``response`` is the parsed answer, or the raw text when it did not parse."""
    record = _common("response", request, provider, external)
    _append(
        path,
        record | {"model": model, "response": response, "verdict": verdict.model_dump(mode="json")},
    )


def read_log(path: str | Path) -> list[dict[str, Any]]:
    return [json.loads(x) for x in Path(path).read_text(encoding="utf-8").splitlines() if x]
