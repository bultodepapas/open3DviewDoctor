"""A public, versioned display isolated from the installation's own studies and jobs."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import threading
import time
from dataclasses import asdict, dataclass
from http.client import HTTPException
from pathlib import Path
from urllib.request import urlopen

from .files import write_private

REPO = "bultodepapas/open3DviewDoctor"
CHANNEL = f"https://raw.githubusercontent.com/{REPO}/main/src/trasluz/app/demo_release.json"
LIMIT = 64 * 1024**2
DAY = 86400


@dataclass(frozen=True)
class Release:
    format: int
    edition: int
    revision: int
    sha256: str

    @property
    def number(self) -> tuple[int, int]:
        return self.edition, self.revision

    @property
    def url(self) -> str:
        tag = f"demo-gold-{self.edition:02d}-v{self.revision}"
        return f"https://github.com/{REPO}/releases/download/{tag}/spine.json.gz"

    def matches(self, data: bytes) -> bool:
        return len(data) <= LIMIT and hashlib.sha256(data).hexdigest() == self.sha256

    @classmethod
    def parse(cls, raw: bytes) -> Release:
        if len(raw) > 1024:
            raise ValueError("Oversize descriptor")
        entry = json.loads(raw)
        if not isinstance(entry, dict) or set(entry) != {"format", "edition", "revision", "sha256"}:
            raise ValueError("Unknown release descriptor")
        if any(
            type(entry[k]) is not int or not 1 <= entry[k] <= 9999
            for k in ("format", "edition", "revision")
        ):
            raise ValueError("Invalid release")
        if (
            entry["format"] != 1
            or not isinstance(entry["sha256"], str)
            or not re.fullmatch("[0-9a-f]{64}", entry["sha256"])
        ):
            raise ValueError("Incompatible demo")
        return cls(**entry)


BUNDLED = Release.parse(Path(__file__).with_name("demo_release.json").read_bytes())


def download(url: str, limit: int, timeout: int) -> bytes:
    # Only the fixed release channel and its numbered data assets. No local fields.
    with urlopen(url, timeout=timeout) as response:
        if not response.url.startswith("https://"):
            raise OSError("Expected HTTPS")
        return response.read(limit + 1)


class Demo:
    def __init__(self, root: Path):
        self.cache = root / "public-demo.json.gz"
        self.index = root / "public-demo.json"
        self.removed = root / "demo-removed"
        self.lock = threading.Lock()
        self.checked_until = 0.0
        try:
            self.release = Release.parse(self.index.read_bytes())
        except (OSError, ValueError, RecursionError):
            self.release = BUNDLED

    def status(self) -> dict:
        return {"edition": f"GOLD {self.release.edition:02d}", "visible": not self.removed.exists()}

    def delete(self) -> None:
        with self.lock:
            write_private(self.removed, "removed\n")
            self.cache.unlink(missing_ok=True)
            self.index.unlink(missing_ok=True)

    def _save(self, release: Release, data: bytes) -> None:
        with tempfile.NamedTemporaryFile(dir=self.cache.parent, delete=False) as tmp:
            try:
                tmp.write(data)
                tmp.close()
                os.replace(tmp.name, self.cache)
            finally:
                Path(tmp.name).unlink(missing_ok=True)
        write_private(self.index, json.dumps(asdict(release)))
        self.release = release

    def open(self) -> bytes | None:
        with self.lock:
            if self.removed.exists():
                return None
            cached = None
            if self.cache.is_file() and self.cache.stat().st_size <= LIMIT:
                data = self.cache.read_bytes()
                if self.release.matches(data):
                    cached = data
            if cached is not None and time.monotonic() < self.checked_until:
                return cached
            # A new laboratory build is never a promotion. Only the reviewed
            # descriptor on main can supersede an already installed edition.
            wanted = max((self.release, BUNDLED), key=lambda item: item.number)
            try:
                entry = Release.parse(download(CHANNEL, 1024, 3))
                if entry.number > wanted.number:
                    wanted = entry
            except (OSError, HTTPException, ValueError, RecursionError):
                pass  # The copy distributed with the code works without the channel.
            if cached is not None and wanted == self.release:
                self.checked_until = time.monotonic() + DAY
                return cached
            try:
                data = download(wanted.url, LIMIT, 30)
                if not wanted.matches(data):
                    raise OSError("Unverified demo")
            except (OSError, HTTPException) as error:
                if cached is not None:
                    return cached
                raise OSError("Unavailable demo") from error
            self._save(wanted, data)
            self.checked_until = time.monotonic() + DAY
            return data
