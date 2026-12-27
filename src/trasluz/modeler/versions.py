"""Every version that an agent handed in, beside the one that a person sees now.

    OUT_DIR/agent/               the current version, see merge.py
    OUT_DIR/agent-versions/N/    the same files, for each version handed in, from 1 on
    OUT_DIR/agent-versions/N/as-handed-in/
                                 the same files as they were before the first audit decision

An audit belongs to the version it is about, so it changes the copy too. It can take shapes away, so
what it found is put beside the result and not lost. (For a version that was audited before this was
done, it is what there was when the next decision came.) Handing in again makes a new number, whoever
does it: two models that worked on one run leave two folders. A number whose folder holds no record was
never finished.
"""

from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path

from .merge import AGENT_RECORD

AGENT_FOLDER = "agent"
VERSIONS_FOLDER = "agent-versions"
HANDED_IN = "as-handed-in"
#: A version that is being replaced, until the new one stands in its place.
_OLD = ".old-"


def versions(run_dir: str | Path) -> dict[int, Path]:
    """The finished versions of a run by number, oldest first."""
    top = Path(run_dir) / VERSIONS_FOLDER
    found = {int(p.name): p for p in top.glob("[0-9]*") if p.name.isdecimal()}
    return {n: found[n] for n in sorted(found) if (found[n] / AGENT_RECORD).is_file()}


def reserve(run_dir: str | Path) -> int:
    """The number for a version that is about to be written, in place of the current one. The
    current one is kept first if it was not yet: it is from before versions were kept, or the
    program ended between writing it and keeping it."""
    run_dir = Path(run_dir)
    top = run_dir / VERSIONS_FOLDER
    top.mkdir(exist_ok=True)
    _finish(top)
    current = run_dir / AGENT_FOLDER / AGENT_RECORD
    if current.is_file() and (number := _number_in(current)) not in versions(run_dir):
        keep(run_dir, number)
    while True:
        number = max((int(p.name) for p in top.iterdir() if p.name.isdecimal()), default=0) + 1
        try:
            (top / str(number)).mkdir()
        except FileExistsError:  # somebody else was faster
            continue
        return number


def _number_in(record: Path) -> int:
    try:
        return json.loads(record.read_text(encoding="utf-8")).get("version") or 1
    except ValueError:
        return 1


def keep(run_dir: str | Path, number: int) -> None:
    """Copy the current version to its number. What was there before the first audit decision stays
    beside it, and nothing is removed before the new copy is whole."""
    top = Path(run_dir) / VERSIONS_FOLDER
    _finish(top)
    made = Path(tempfile.mkdtemp(dir=top, prefix=".new-"))
    for f in (Path(run_dir) / AGENT_FOLDER).iterdir():
        shutil.copyfile(f, made / f.name)
    target = top / str(number)
    if target.exists():
        target.rename(top / f"{_OLD}{number}")
    made.rename(target)
    _finish(top)


def _finish(top: Path) -> None:
    """Puts away what ``keep`` replaced, also after it was cut short."""
    for old in top.glob(f"{_OLD}*"):
        target = top / old.name.removeprefix(_OLD)
        if not target.exists():
            old.rename(target)
            continue
        first = old / HANDED_IN if (old / HANDED_IN).is_dir() else old
        if (first / AGENT_RECORD).is_file() and not (target / HANDED_IN).exists():
            first.rename(target / HANDED_IN)
        shutil.rmtree(old, ignore_errors=True)


__all__ = ["AGENT_FOLDER", "HANDED_IN", "VERSIONS_FOLDER", "keep", "reserve", "versions"]
