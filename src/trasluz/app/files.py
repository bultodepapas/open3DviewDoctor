"""The data directory: private files, the lock of the one service, and the log of what was done."""

from __future__ import annotations

import fcntl
import json
import os
import tempfile
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, Any


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def private_folder(path: Path) -> Path:
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.chmod(0o700)
    return path


def write_private(path: Path, text: str) -> None:
    """Replaces a file in one step. Only its owner can read it, also while it is written."""
    descriptor, name = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")  # mode 0600
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(name, path)
    except BaseException:
        with suppress(OSError):
            os.unlink(name)
        raise


def read_json(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


class Taken(RuntimeError):
    """Another program holds this lock."""


def take(path: Path) -> IO[str]:
    """Holds a lock file until it is closed or the process ends, however it ends."""
    lock = open(path, "w", encoding="ascii")  # noqa: SIM115 - held for the life of the caller
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        lock.close()
        raise Taken(path.name) from None
    return lock


class AuditLog:
    """One JSON object per line: what was done, when, to which study by its random id.

    No study content, no file name, no question, no answer, no key.
    """

    def __init__(self, path: Path):
        self._path = path

    def __call__(self, event: str, **facts: Any) -> None:
        line = json.dumps({"time": now(), "event": event, **facts}, separators=(",", ":")) + "\n"
        descriptor = os.open(self._path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        with os.fdopen(descriptor, "ab") as f:
            f.write(line.encode())
            f.flush()
            os.fsync(f.fileno())
