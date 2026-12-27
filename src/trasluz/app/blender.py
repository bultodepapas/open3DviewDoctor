"""Runs a reviewed studio template in Blender, as a separate program (decisions 5, 18 and 25).

The job file was written and checked by ``trasluz.tools``; the template checks it again. Nothing
here builds a job, and no other script can be named.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

from trasluz.tools.pictures import RENDER_RECORD, VALIDATOR

TEMPLATES = ("still", "context", "turntable")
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


def command(blender: str, job: Path) -> list[str]:
    template = json.loads(job.read_text(encoding="utf-8"))["template"]
    if template not in TEMPLATES:
        raise ValueError("the job names no reviewed template")
    script = VALIDATOR.parent / "templates" / f"{template}.py"
    call = [blender, "-b", "--offline-mode", "--factory-startup", "--disable-autoexec"]
    call += ["--python-exit-code", "1", "-P", str(script), "--", str(job)]
    queue = os.environ.get("TRASLUZ_GPU_RUN")  # one job at a time on the card
    return [queue, *call] if queue else call


def render(job: Path) -> None:
    """Makes the pictures of one job. A ``trasluz.tools.context.Renderer``."""
    blender = find_blender()
    if blender is None:
        raise RenderFailed("Blender is not installed")
    environment = {k: os.environ[k] for k in _ENVIRONMENT if k in os.environ}
    with open(job.parent / "blender.log", "wb") as log:
        done = subprocess.run(
            command(blender, job),
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            env=environment,
            cwd=job.parent,
            timeout=TIMEOUT_S,
            check=False,
        )
    if done.returncode != 0:
        raise RenderFailed(f"exit code {done.returncode}")
    if not (job.parent / "renders" / RENDER_RECORD).is_file():
        raise RenderFailed("no record was written")
