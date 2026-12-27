"""Receiving a study: one request per file, written to disk as it arrives.

The names and folders on the person's machine are never sent, so there is no name to escape with
and none to keep. A ZIP stays closed here: the ingest stage opens it, with its own checks.
"""

from __future__ import annotations

import os
import shutil
import threading
from collections.abc import Callable
from pathlib import Path

from trasluz.ingest.discover import DEFAULT_LIMITS, Limits
from trasluz.tools import StudyEntry

from .files import now
from .store import Store, Study

#: Space that an upload must leave free, for what is made from it and for the machine itself.
KEEP_FREE_BYTES = 5 << 30
_CHUNK = 1 << 20


class UploadRefused(RuntimeError):
    """``code`` names the reason; the page has the words."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


class Uploads:
    """The limits are those of the ingest stage, applied to the files as they arrive."""

    def __init__(
        self,
        store: Store,
        limits: Limits = DEFAULT_LIMITS,
        free_bytes: Callable[[Path], int] = lambda path: shutil.disk_usage(path).free,
    ):
        self._store = store
        self._free_bytes = free_bytes
        self.limits = limits
        self._lock = threading.Lock()
        #: Study to file number to size: what has arrived or is arriving.
        self._sizes: dict[str, dict[int, int]] = {}

    def receive(self, study_id: str, number: int, size: int, read: Callable[[int], bytes]) -> None:
        """Takes ``size`` bytes from ``read``. A file that arrives again replaces the first one."""
        study = self._store.get(study_id)
        if study.state != "uploading":
            raise UploadRefused("not_uploading")
        folder = self._store.folder(study_id) / "upload"
        self._reserve(study_id, number, size)
        part = folder / f".part-{number:06d}-{threading.get_ident()}"
        try:
            left = size
            with open(part, "xb", opener=_private) as f:
                while left:
                    chunk = read(min(left, _CHUNK))
                    if not chunk:
                        raise UploadRefused("cut_short")
                    f.write(chunk)
                    left -= len(chunk)
            os.replace(part, folder / f"{number:06d}")
        except BaseException:
            part.unlink(missing_ok=True)
            with self._lock:
                self._sizes.get(study_id, {}).pop(number, None)
            raise

    def _reserve(self, study_id: str, number: int, size: int) -> None:
        with self._lock:
            sizes = self._sizes.setdefault(study_id, {})
            others = sum(s for n, s in sizes.items() if n != number)
            if number >= self.limits.max_files:
                raise UploadRefused("too_many_files")
            if others + size > self.limits.max_total_bytes:
                raise UploadRefused("too_large")
            if self._free_bytes(self._store.root) - size < KEEP_FREE_BYTES:
                raise UploadRefused("disk_full")
            sizes[number] = size

    def has_room(self) -> bool:
        """Whether a run may be started that is not the first: each one takes its own space."""
        return self._free_bytes(self._store.root) >= KEEP_FREE_BYTES

    def finish(self, study_id: str, files: int) -> Study:
        """Queues the study once everything the page meant to send is here."""
        with self._store.lock:
            study = self._store.get(study_id)
            if study.state != "uploading":
                raise UploadRefused("not_uploading")
            folder = self._store.folder(study_id) / "upload"
            arrived = sorted(folder.iterdir())
            if not files or [p.name for p in arrived] != [f"{n:06d}" for n in range(files)]:
                raise UploadRefused("incomplete")
            # A single file is named itself: only then may it be a ZIP or a NIfTI file.
            source = "upload" if files > 1 else f"upload/{arrived[0].name}"
            self._store.set_up_workspace(study_id, StudyEntry(source=source, data_class=study.kind))
            with self._lock:
                self._sizes.pop(study_id, None)
            return self._store.update(
                study_id,
                state="queued",
                queued=now(),
                files=files,
                bytes=sum(p.stat().st_size for p in arrived),
            )

    def forget(self, study_id: str) -> None:
        with self._lock:
            self._sizes.pop(study_id, None)


def _private(path: str, flags: int) -> int:
    return os.open(path, flags, 0o600)
