"""Runs a reviewed studio template in Blender, as a separate program (decisions 5, 18 and 25).

A job was written by ``trasluz.tools`` and is checked by the studio's own check; the template
checks it again. Nothing here builds a job, and no other script can be named.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

from .pictures import RENDER_RECORD, VALIDATOR

#: Templates that wait for the graphics card by themselves, for the seconds in which they need it.
#: Started behind the queue they would wait for their own turn to end.
OWN_TURN = ("look", "compare")
TEMPLATES = ("still", "context", "turntable", *OWN_TURN)
#: Names the command that starts another when the graphics card is free.
QUEUE = "TRASLUZ_GPU_RUN"
#: Includes waiting for the graphics card behind another job.
TIMEOUT_S = 2 * 3600
#: What Blender gets of this process's environment. No setting of the application is among them.
_ENVIRONMENT = ("PATH", "HOME", "LANG", "LD_LIBRARY_PATH", "TMPDIR", "CUDA_VISIBLE_DEVICES")


class RenderFailed(RuntimeError):
    """Blender stopped without a record of its pictures. The details are in the job's log."""


def find_blender() -> str | None:
    """``TRASLUZ_BLENDER``, or ``blender`` on the path. None: pictures are left out."""
    named = os.environ.get("TRASLUZ_BLENDER")
    return shutil.which(named or "blender")


def _template(job: Path) -> str:
    template = json.loads(job.read_text(encoding="utf-8"))["template"]
    if template not in TEMPLATES:
        raise ValueError("the job names no reviewed template")
    return template


def command(blender: str, job: Path) -> list[str]:
    template = _template(job)
    script = VALIDATOR.parent / "templates" / f"{template}.py"
    call = [blender, "-b", "--offline-mode", "--factory-startup", "--disable-autoexec"]
    call += ["--python-exit-code", "1", "-P", str(script), "--", str(job)]
    queue = os.environ.get(QUEUE)  # one job at a time on the card
    return [queue, *call] if queue and template not in OWN_TURN else call


def environment(job: Path) -> dict[str, str]:
    names = (*_ENVIRONMENT, QUEUE) if _template(job) in OWN_TURN else _ENVIRONMENT
    return {k: os.environ[k] for k in names if k in os.environ}


def render(job: Path, timeout_s: float = TIMEOUT_S) -> None:
    """Makes the pictures of one job. A ``trasluz.tools.context.Renderer``."""
    blender = find_blender()
    if blender is None:
        raise RenderFailed("Blender is not installed")
    with open(job.parent / "blender.log", "wb") as log:
        done = subprocess.run(
            command(blender, job),
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            env=environment(job),
            cwd=job.parent,
            timeout=timeout_s,
            check=False,
        )
    if done.returncode != 0:
        raise RenderFailed(f"exit code {done.returncode}")
    if not (job.parent / "renders" / RENDER_RECORD).is_file():
        raise RenderFailed("no record was written")


__all__ = ["RenderFailed", "command", "environment", "find_blender", "render"]
