"""Where two versions of the model are farthest apart, asked for one structure at a time.

The measuring is ``trasluz.compare.places``, in a process of its own: it reads two models into
memory. What it found is kept while the files are the same. Only one is measured at a time.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
from collections import OrderedDict
from pathlib import Path
from typing import Any

import trasluz

from .study import AGENT_FILES, StudyFiles

#: Asked for beside the files of a study: ``/study/changes.json?key=<structure>``.
NAME = "changes.json"
MEASURED = "model.glb"
AGENTS = AGENT_FILES[0]
_KEY = re.compile(r"\w{1,80}", re.ASCII)
#: As two runs are compared: triangles with a side longer than this many voxel sides are divided.
_SAMPLE_SIDES = 1.5
_LONGEST_S = 300
_NOT_COMPARABLE = 3
_KEPT = 200


class NoChanges(LookupError):
    """There is no second version, or no structure of that name can be asked for."""


class ChangesRefused(RuntimeError):
    """``code``: 'not_comparable' or 'failed'."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


class Changes:
    def __init__(self) -> None:
        self._one = threading.Lock()
        self._kept: OrderedDict[tuple, dict[str, Any]] = OrderedDict()
        self._process: subprocess.Popen | None = None
        self._closing = False

    def of(self, study: StudyFiles, key: str) -> dict[str, Any]:
        """Between the measured model of a run and the agent's version of it."""
        return self.between((study, MEASURED), (study, AGENTS), key)

    def between(
        self, a: tuple[StudyFiles, str], b: tuple[StudyFiles, str], key: str
    ) -> dict[str, Any]:
        """Each side: the files of a run, and which of its two models."""
        paths = [study.open_path(name) for study, name in (a, b)]
        if None in paths or not _KEY.fullmatch(key):
            raise NoChanges(key)
        side = _SAMPLE_SIDES * max(_voxel_mm(study) for study, _ in (a, b))
        runs = [study.root for study, _ in (a, b)]
        asked = (key, side, *((str(p), p.stat().st_mtime_ns) for p in paths))
        with self._one:
            if asked not in self._kept:
                more = [] if runs[0] == runs[1] else ["--runs", *map(str, runs)]
                self._kept[asked] = self._measure([*map(str, paths), key, str(side), *more])
                while len(self._kept) > _KEPT:
                    self._kept.popitem(last=False)
            return self._kept[asked]

    def _measure(self, arguments: list[str]) -> dict[str, Any]:
        source = str(Path(trasluz.__file__).resolve().parents[1])
        search = [source, *filter(None, [os.environ.get("PYTHONPATH")])]
        self._process = subprocess.Popen(
            [sys.executable, "-m", "trasluz.compare.places", *arguments],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env={**os.environ, "PYTHONPATH": os.pathsep.join(search)},
        )
        try:
            if self._closing:
                self._process.kill()
            said, _ = self._process.communicate(timeout=_LONGEST_S)
            code = self._process.returncode
        except subprocess.TimeoutExpired:
            raise ChangesRefused("failed") from None
        finally:
            self._process.kill()
            self._process.wait()
            self._process = None
        if code:
            raise ChangesRefused("not_comparable" if code == _NOT_COMPARABLE else "failed")
        return json.loads(said)

    def close(self) -> None:
        self._closing = True
        if process := self._process:
            process.kill()


def _voxel_mm(study: StudyFiles) -> float:
    path = study.open_path("report.json")
    try:
        grid = json.loads(path.read_text(encoding="utf-8"))["acquisition"] if path else {}
        return float(max(grid["voxel_size_mm"]))
    except (KeyError, TypeError, ValueError, OSError):
        return 1.0


__all__ = ["AGENTS", "MEASURED", "NAME", "Changes", "ChangesRefused", "NoChanges"]
