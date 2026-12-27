"""Every version that an agent handed in, beside the one that a person sees now.

    OUT_DIR/agent/               the current version, see merge.py
    OUT_DIR/agent-versions/N/    the same files, for each version handed in, from 1 on

An audit belongs to the version it is about, so it changes the copy too. Handing in again makes a
new number, whoever does it: two models that worked on one run leave two folders. A number whose
folder holds no record was never finished.
"""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from .merge import AGENT_RECORD

AGENT_FOLDER = "agent"
VERSIONS_FOLDER = "agent-versions"


def versions(run_dir: str | Path) -> dict[int, Path]:
    """The finished versions of a run by number, oldest first."""
    top = Path(run_dir) / VERSIONS_FOLDER
    found = {int(p.name): p for p in top.glob("[0-9]*") if p.name.isdecimal()}
    return {n: found[n] for n in sorted(found) if (found[n] / AGENT_RECORD).is_file()}


def reserve(run_dir: str | Path) -> int:
    """The number for a version that is about to be written."""
    run_dir = Path(run_dir)
    top = run_dir / VERSIONS_FOLDER
    first = not top.exists()
    top.mkdir(exist_ok=True)
    if first and (run_dir / AGENT_FOLDER / AGENT_RECORD).is_file():
        keep(run_dir, 1)  # one from before versions were kept
    while True:
        number = max((int(p.name) for p in top.iterdir() if p.name.isdecimal()), default=0) + 1
        try:
            (top / str(number)).mkdir()
        except FileExistsError:  # somebody else was faster
            continue
        return number


def keep(run_dir: str | Path, number: int) -> None:
    """Copy the current version to its number, in place of what was there."""
    top = Path(run_dir) / VERSIONS_FOLDER
    made = Path(tempfile.mkdtemp(dir=top, prefix=".new-"))
    for f in (Path(run_dir) / AGENT_FOLDER).iterdir():
        shutil.copyfile(f, made / f.name)
    target = top / str(number)
    shutil.rmtree(target, ignore_errors=True)
    made.rename(target)


__all__ = ["AGENT_FOLDER", "VERSIONS_FOLDER", "keep", "reserve", "versions"]
