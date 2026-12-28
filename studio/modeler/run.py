# SPDX-License-Identifier: GPL-3.0-or-later
"""Runs library operations or one agent script on a box. In Blender, or in plain Python.

    blender -b --offline-mode --factory-startup --disable-autoexec --python-exit-code 1 \
      -P studio/modeler/run.py -- BOX
    python -I studio/modeler/run.py BOX            # numpy operations only

``BOX/in`` holds the evidence, ``BOX/now`` the parts as they are, ``BOX/job.json`` what to do and
``BOX/out`` takes the result. The host reads ``out`` as untrusted data. Agent scripts run only
inside the sandbox that ``trasluz.modeler.sandbox`` builds; this file does not provide one.
"""

from __future__ import annotations

import json
import sys
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from modeler import operations, workshop

sys.modules["workshop"] = workshop


def _run_operations(job):
    log = []
    for case in job["cases"]:
        workshop.case = case
        piece = workshop.load(job["structure"], job["part"])
        role = job["role"]
        for step in job["operations"]:
            started = time.monotonic()
            points, triangles = workshop.run(piece, step["name"], **step["parameters"])
            piece.points, piece.triangles = points, triangles
            made = operations.CATALOGUE[step["name"]]["makes"]
            role = "surface" if step["name"] in ("reset", "rebuild", "fit_reference") else workshop.lowest(role, made)
            if made in ("bridge", "ghost", "completion", "inferred"):
                role = made
            log.append(
                {
                    "case": case,
                    "name": step["name"],
                    "triangles": len(triangles),
                    "seconds": round(time.monotonic() - started, 2),
                    "facts": piece.facts or {},
                }
            )
        workshop.save(job["structure"], piece.points, piece.triangles, job["save_as"], role)
    return log


def _support(job):
    """What every basis says about one part, ``in/ID.asked.npz``. Nothing is saved."""
    piece = workshop.load(job["structure"])
    points, triangles = workshop.asked(job["structure"])
    return operations.support(piece, points, triangles, job.get("taken_from"))


def _run_script(job):
    code = (workshop.BOX / "script.py").read_text("utf-8")
    for case in job["cases"]:
        workshop.case = case
        exec(compile(code, "script.py", "exec"), {"__name__": "__main__"})  # noqa: S102
    return []


def main():
    args = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else sys.argv[1:]
    workshop.BOX = Path(args[0])
    sys.stdout.reconfigure(line_buffering=True)  # what a stopped script printed is not lost
    if "bpy" in sys.modules or "-P" in sys.argv:
        import bpy

        bpy.ops.wm.read_factory_settings(use_empty=True)
    job = json.loads((workshop.BOX / "job.json").read_text("utf-8"))
    try:
        if job["kind"] == "support":
            workshop.finish({"ok": True, "support": _support(job)})
            return
        log = _run_script(job) if job["kind"] == "script" else _run_operations(job)
        workshop.finish({"ok": True, "log": log})
    except operations.Refused as error:
        workshop.finish({"ok": False, "refused": str(error)[:300]})
    except Exception as error:  # noqa: BLE001 - told to the host, which decides what to repeat
        lines = [f.lineno for f in traceback.extract_tb(error.__traceback__) if f.filename == "script.py"]
        workshop.finish(
            {
                "ok": False,
                "error": type(error).__name__,
                "line": lines[-1] if lines else None,
                "message": str(error)[:300],
            }
        )
    sys.stdout.flush()


main()
