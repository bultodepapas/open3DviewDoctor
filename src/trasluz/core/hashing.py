"""Content hashes. Every artefact is written with one and checked when read."""

from __future__ import annotations

import hashlib
from pathlib import Path

_CHUNK = 1 << 20


class HashMismatch(RuntimeError):
    """A file does not match the hash recorded for it. Do not use the file."""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(_CHUNK):
            h.update(chunk)
    return h.hexdigest()


def sidecar_path(path: str | Path) -> Path:
    path = Path(path)
    return path.with_name(path.name + ".sha256")


def write_sidecar(path: str | Path) -> str:
    """Hash ``path`` and record the hash next to it. Returns the hash."""
    digest = sha256_file(path)
    sidecar_path(path).write_text(digest + "\n", encoding="ascii")
    return digest


def verify_sidecar(path: str | Path) -> str:
    """Check ``path`` against its recorded hash. Raises :class:`HashMismatch` on any difference."""
    side = sidecar_path(path)
    if not side.exists():
        raise HashMismatch(f"{path}: no recorded hash")
    expected = side.read_text(encoding="ascii").strip()
    actual = sha256_file(path)
    if actual != expected:
        raise HashMismatch(f"{path}: recorded {expected[:12]}…, found {actual[:12]}…")
    return actual
