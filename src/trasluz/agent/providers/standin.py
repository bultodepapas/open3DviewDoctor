"""A provider played through files, to test the loop without a key.

The request file holds the body that the Anthropic adapter would send. Whoever plays the model
follows STANDIN.md.
"""

from __future__ import annotations

import base64
import fcntl
import hashlib
import json
import os
import re
import tempfile
import time
from pathlib import Path
from typing import Any

from ..config import ProviderConfig
from ..messages import ProviderError, Reply, Request
from .anthropic import message_body, read_content

DEFAULT_TIMEOUT_S = 900.0
MAX_RESPONSE_BYTES = 1_000_000
#: An answer that is no valid JSON may still be being written. After this long it counts.
SETTLE_S = 2.0
POLL_S = 0.1
#: Written when the session is closed: whoever plays the model can stop.
FINISHED = "SESSION-FINISHED"
_NUMBER = re.compile(r"(?:request|response)-(\d{4,})\b.*")


def _write(path: Path, content: str | bytes) -> None:
    """In one step, readable by its owner only: a reader never sees half a file."""
    descriptor, name = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    with os.fdopen(descriptor, "wb") as f:
        f.write(content if isinstance(content, bytes) else content.encode())
    os.replace(name, path)


def _parse(data: bytes, request_id: str, number: int) -> Reply:
    try:
        answer = json.loads(data)
    except (ValueError, RecursionError):
        raise ProviderError("malformed_reply") from None
    # The id is new for every request, so an answer to another one cannot be taken for this.
    if not isinstance(answer, dict) or answer.get("request_id") != request_id:
        raise ProviderError("malformed_reply")
    content = answer.get("content")
    if isinstance(content, list):
        content = [
            {**b, "id": b.get("id") or f"toolu_standin_{number:04d}_{n}"}
            if isinstance(b, dict) and b.get("type") == "tool_use"
            else b
            for n, b in enumerate(content, start=1)
        ]
        if any(
            not isinstance(b, dict) or b.get("type") not in ("text", "tool_use") for b in content
        ):
            raise ProviderError("malformed_reply")
    text, calls = read_content(content)
    return Reply("tools" if calls else "answer", text, calls, content, len(data))


class StandIn:
    tool_format = "anthropic"

    def __init__(self, config: ProviderConfig):
        assert config.exchange_dir is not None
        self.folder = Path(config.exchange_dir)
        self._model = config.model
        self._timeout_s = config.timeout_s or DEFAULT_TIMEOUT_S

    def encode(self, request: Request) -> bytes:
        body = message_body(self._model, request)
        return json.dumps(body, ensure_ascii=False, indent=1).encode()

    def ready(self) -> None:
        """Raises :class:`ProviderError` when the folder cannot be used."""
        try:
            self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
            with tempfile.TemporaryFile(dir=self.folder):
                pass
        except OSError:
            raise ProviderError("exchange_failed") from None

    def send(self, body: bytes) -> Reply:
        self.ready()
        try:
            with open(self.folder / ".lock", "w", encoding="ascii") as lock:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    raise ProviderError("standin_busy") from None
                return self._exchange(json.loads(body))
        except OSError:
            raise ProviderError("exchange_failed") from None

    def close(self) -> None:
        """Write the end marker, unless another session is using the folder."""
        try:
            with open(self.folder / ".lock", "w", encoding="ascii") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                _write(self.folder / FINISHED, "The session is over. No more requests follow.\n")
        except OSError:  # busy, or the folder is gone: then nobody waits for the marker
            pass

    def _exchange(self, body: dict[str, Any]) -> Reply:
        used = [int(m[1]) for p in self.folder.iterdir() if (m := _NUMBER.fullmatch(p.name))]
        number = max(used, default=0) + 1
        request_id = f"{number:04d}-{os.urandom(6).hex()}"
        request_file = self.folder / f"request-{number:04d}.json"
        response_file = self.folder / f"response-{number:04d}.json"
        (self.folder / FINISHED).unlink(missing_ok=True)  # of an earlier session in this folder
        self._pictures_as_files(body)
        record = {"request_id": request_id, "answer_in": response_file.name, "request": body}
        _write(request_file, json.dumps(record, ensure_ascii=False, indent=1) + "\n")
        try:
            return _parse(self._await(response_file), request_id, number)
        except ProviderError as error:
            if error.reason == "timeout":
                # Out of the way, so that nobody answers a request that is no longer waited for.
                os.replace(request_file, self.folder / f"request-{number:04d}.expired.json")
            raise

    def _pictures_as_files(self, body: dict[str, Any]) -> None:
        """A picture beside the request, named in its place: base64 text cannot be looked at."""
        for message in body.get("messages", []):
            for block in message["content"] if message["role"] == "user" else []:
                parts = block.get("content")
                for part in parts if isinstance(parts, list) else []:
                    if part.get("type") != "image":
                        continue
                    png = base64.b64decode(part["source"]["data"])
                    name = f"picture-{hashlib.sha256(png).hexdigest()[:12]}.png"
                    if not (self.folder / name).is_file():
                        _write(self.folder / name, png)
                    part["source"] = {"type": "file", "name": name}

    def _await(self, path: Path) -> bytes:
        deadline = time.monotonic() + self._timeout_s
        seen: tuple[bytes, float] | None = None
        while True:
            now = time.monotonic()
            if path.is_file():
                with path.open("rb") as f:
                    data = f.read(MAX_RESPONSE_BYTES + 1)
                if len(data) > MAX_RESPONSE_BYTES:
                    raise ProviderError("malformed_reply")
                try:
                    json.loads(data)
                    return data
                except (ValueError, RecursionError):
                    if seen is None or seen[0] != data:
                        seen = (data, now)
                    elif now - seen[1] > SETTLE_S:
                        return data
            if now > deadline:
                raise ProviderError("timeout")
            time.sleep(POLL_S)
