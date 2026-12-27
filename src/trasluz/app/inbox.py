"""Taking in studies that already lie on the machine the application runs on.

Whoever can write into the data directory runs the installation. A study that this person puts
into ``inbox/personal``, ``inbox/public`` or ``inbox/synthetic`` is taken in as that kind, as if it
had come through the page: the folder it was put into is the person's statement about the images.

One entry of such a folder is one study: a folder of files, or a single file (a ZIP, a NIfTI file).
The entry is moved, not copied, and its files are numbered: as with an upload, no name and no
folder of the person's is kept. An entry whose name starts with a dot is left alone, so a study can
be copied under such a name and renamed when it is whole. What cannot be taken in is moved to
``inbox/refused`` and the log says why.
"""

from __future__ import annotations

import os
import shutil
import threading
import time
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path
from typing import get_args

from .files import AuditLog, private_folder
from .store import Kind, Store
from .uploads import KEEP_FREE_BYTES, UploadRefused, Uploads

FOLDER = "inbox"
REFUSED = "refused"
#: An entry is taken in once nothing in it was written for this long.
SETTLED_S = 20.0
_LOOK_EVERY_S = 5.0


class Inbox(threading.Thread):
    def __init__(
        self,
        folder: Path,
        store: Store,
        uploads: Uploads,
        audit: AuditLog,
        wake: Callable[[], None],
        *,
        settled_s: float = SETTLED_S,
        free_bytes: Callable[[Path], int] = lambda path: shutil.disk_usage(path).free,
    ):
        super().__init__(name="inbox", daemon=True)
        self.folder = private_folder(folder)
        for kind in (*get_args(Kind), REFUSED):
            private_folder(self.folder / kind)
        self._store = store
        self._uploads = uploads
        self._audit = audit
        self._wake = wake
        self._settled_s = settled_s
        self._free_bytes = free_bytes
        self._closing = threading.Event()
        self._said: set[str] = set()

    def run(self) -> None:
        while not self._closing.wait(_LOOK_EVERY_S):
            self.look()

    def close(self) -> None:
        self._closing.set()

    def look(self) -> list[str]:
        """Takes in what is ready. Returns the ids of the new studies."""
        taken = []
        for kind in get_args(Kind):
            try:
                entries = sorted(self.folder.joinpath(kind).iterdir())
            except OSError:
                continue
            for entry in entries:
                if entry.name.startswith("."):
                    continue
                try:
                    study_id = self._take(kind, entry)
                except OSError as error:
                    # Left where it is: the next look tries again. The log says it once.
                    if f"{kind}/{entry.name}" not in self._said:
                        self._said.add(f"{kind}/{entry.name}")
                        self._audit("inbox_failed", kind=kind, error=type(error).__name__)
                    continue
                if study_id:
                    taken.append(study_id)
        if taken:
            self._wake()
        return taken

    def _take(self, kind: Kind, entry: Path) -> str | None:
        files = _files(entry)
        if files is None:
            return self._refuse(kind, entry, "not_a_study")
        if time.time() - _newest(entry) < self._settled_s:
            return None  # still being written
        size = sum(p.lstat().st_size for p in files)
        limits = self._uploads.limits
        if not files:
            return self._refuse(kind, entry, "empty")
        if len(files) > limits.max_files:
            return self._refuse(kind, entry, "too_many_files")
        if size > limits.max_total_bytes:
            return self._refuse(kind, entry, "too_large")
        same_disk = entry.stat().st_dev == self._store.root.stat().st_dev
        if not same_disk and self._free_bytes(self._store.root) - size < KEEP_FREE_BYTES:
            return self._refuse(kind, entry, "disk_full")
        study = self._store.create(kind)
        upload = self._store.folder(study.id) / "upload"
        try:
            for number, path in enumerate(files):
                target = upload / f"{number:06d}"
                shutil.move(path, target)
                target.chmod(0o600)
            self._uploads.finish(study.id, len(files))
        except (OSError, UploadRefused):
            # No half study is left behind, and no file is lost: what was moved already goes to
            # the refused folder beside the rest of the entry.
            with suppress(OSError):
                shutil.move(upload, self._free_name(f"{entry.name}.moved"))
            with suppress(Exception):
                self._store.delete(study.id)
            with suppress(OSError):
                self._refuse(kind, entry, "failed")
            return None
        if entry.is_dir():
            shutil.rmtree(entry, ignore_errors=True)
        self._audit("inbox_taken", study=study.id, kind=kind, files=len(files), bytes=size)
        return study.id

    def _refuse(self, kind: Kind, entry: Path, reason: str) -> None:
        os.replace(entry, self._free_name(entry.name))
        self._audit("inbox_refused", kind=kind, reason=reason)

    def _free_name(self, name: str) -> Path:
        target = self.folder / REFUSED / name
        number = 1
        while target.exists() or target.is_symlink():
            number += 1
            target = self.folder / REFUSED / f"{name}-{number}"
        return target


def _files(entry: Path) -> list[Path] | None:
    """The files of one entry, in a fixed order. None: neither a file nor a folder.

    Links are not followed and hidden files are left out, as are the folders some systems add.
    """
    if entry.is_symlink():
        return None
    if entry.is_file():
        return [entry]
    if not entry.is_dir():
        return None
    found = []
    for folder, folders, names in os.walk(entry, followlinks=False):
        folders[:] = sorted(f for f in folders if not f.startswith((".", "__MACOSX")))
        for name in sorted(names):
            path = Path(folder, name)
            if not name.startswith(".") and path.is_file() and not path.is_symlink():
                found.append(path)
    return found


def _newest(entry: Path) -> float:
    """When anything in the entry last changed, hidden files included: a program that copies a
    study may write under a hidden name first, and may give a file the date of its original."""
    paths = [entry]
    if entry.is_dir() and not entry.is_symlink():
        for folder, folders, names in os.walk(entry, followlinks=False):
            paths += [Path(folder, n) for n in (*folders, *names)]
    newest = 0.0
    for path in paths:
        with suppress(OSError):
            status = path.lstat()
            newest = max(newest, status.st_mtime, status.st_ctime)
    return newest
