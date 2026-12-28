"""Running the workshop: library operations anywhere, an agent's own script only in a sandbox.

The sandbox needs no root. It is built from Linux namespaces with util-linux tools:

- a network namespace with no interface but a loopback that is down;
- a new root folder (``pivot_root``) that holds ``/usr``, Blender and the workshop, read-only, and
  the box of this one step; the study, the run folder and every other file do not exist there;
- a PID namespace, so no other process can be seen or signalled, and so all of them end together;
- no capability, no way to regain one, no further user namespace;
- limits: wall clock, processor time, size of a file, room for results, and memory. Memory and the
  number of processes are held by a systemd user scope where there is one, otherwise memory by the
  address space limit.

What it does not do: filter system calls. A fault in the kernel itself stays reachable.

Where this cannot be built (macOS, or a Linux that forbids user namespaces), an agent's script is
refused. ``TRASLUZ_UNSAFE_SCRIPTS=1`` lifts that for development with phantoms.
"""

from __future__ import annotations

import ast
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any, Literal

STUDIO = Path(__file__).resolve().parents[3] / "studio" / "modeler"
JAIL = Path(__file__).with_name("resources") / "jail.sh.txt"
UNSAFE = "TRASLUZ_UNSAFE_SCRIPTS"
_SYSTEM = "/usr/sbin:/usr/bin:/sbin:/bin"
_TOOLS = ("unshare", "setpriv", "prlimit", "pivot_root", "mount")

Status = Literal["done", "time_limit", "memory_limit", "processor_limit", "killed", "failed"]


@dataclass(frozen=True)
class Limits:
    """Per step. The defaults are choices; a whole abdomen needs well under them."""

    wall_s: float = 300
    memory_mb: int = 6000
    result_mb: int = 600
    processes: int = 128


@dataclass(frozen=True)
class Outcome:
    status: Status
    exit_code: int | None
    log: str
    """The end of what the program printed."""
    used: str = ""
    """What it had used when it was stopped, for the one who has to change the step."""
    cut: bool = False
    """It printed more than ``log`` holds."""


class NoSandbox(RuntimeError):
    """Free code cannot be contained here, so it is not run."""


class ScriptRefused(ValueError):
    """The script asks for something the sandbox would not give it anyway."""


def workshop_present() -> bool:
    return (STUDIO / "run.py").is_file()


@cache
def blender() -> Path | None:
    """The Blender program, resolved to its own folder."""
    found = os.environ.get("TRASLUZ_BLENDER") or shutil.which("blender")
    return Path(found).resolve() if found and Path(found).exists() else None


def contained() -> bool:
    """Whether the sandbox can be built here."""
    return obstacle() is None


@cache
def obstacle() -> str | None:
    """Why the sandbox cannot be built here, for the operator. Tried once, with a harmless command."""
    if not sys.platform.startswith("linux"):
        return "it needs Linux"
    missing = [t for t in _TOOLS if shutil.which(t, path=_SYSTEM) is None]
    if missing:
        return f"these programs are missing: {', '.join(missing)}"
    if blender() is None:
        return "Blender was not found; set TRASLUZ_BLENDER"
    with tempfile.TemporaryDirectory(prefix="trasluz-box-") as folder:
        box = Path(folder)
        (box / "out").mkdir()
        try:
            done = run_contained(box, ["/usr/bin/true"], Limits(wall_s=60))
        except OSError as error:
            return str(error)
    return None if done.status == "done" else f"{done.status}: {done.log.strip()[-500:]}"


@cache
def _scope() -> tuple[str, ...]:
    """The prefix that holds memory and processes, if this user has a systemd manager."""
    if shutil.which("systemd-run") is None:
        return ()
    probe = ["systemd-run", "--user", "--scope", "--quiet", "-p", "MemoryMax=50M", "true"]
    try:
        done = subprocess.run(probe, capture_output=True, timeout=20, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return ()
    return ("systemd-run", "--user", "--scope", "--quiet") if done.returncode == 0 else ()


def run_contained(box: Path, command: list[str], limits: Limits) -> Outcome:
    """Run a command that sees nothing but ``box`` (at ``/work``), Blender and the workshop."""
    program = blender()
    if program is None:
        raise NoSandbox("Blender is not installed here")
    scope = _scope()
    held = []
    if scope:
        held = [
            *scope,
            *("-p", f"MemoryMax={limits.memory_mb}M", "-p", "MemorySwapMax=0"),
            *("-p", f"TasksMax={limits.processes}"),
        ]
    bounds = [
        "prlimit",
        "--core=0",
        "--nofile=512",
        f"--fsize={limits.result_mb * 1_000_000}",
        f"--cpu={_cpu_s(limits)}",
        *([] if scope else [f"--as={limits.memory_mb * 1_000_000}"]),
        "--",
    ]
    apart = [
        *("unshare", "--user", "--map-root-user", "--mount", "--pid", "--fork", "--kill-child"),
        *("--net", "--ipc", "--uts", "--cgroup", "--"),
    ]
    with tempfile.TemporaryDirectory(prefix="trasluz-root-") as root:
        jail = ["sh", str(JAIL), root, str(box.resolve()), str(STUDIO), str(program.parent)]
        whole = [*held, *bounds, *apart, *jail, str(limits.result_mb), *command]
        return _run(whole, limits)


#: Of what a program printed, this much is read: the end.
_LOG_BYTES = 4000


def _run(command: list[str], limits: Limits) -> Outcome:
    keep = ("PATH", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS", "LANG")
    environment = {k: os.environ[k] for k in keep if k in os.environ}
    with tempfile.TemporaryFile() as log:
        process = subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            env=environment,
            start_new_session=True,
        )
        end, late = time.monotonic() + limits.wall_s, False
        try:
            # Not Popen.wait: only wait4 says what the program and its children used.
            done, status, use = os.wait4(process.pid, os.WNOHANG)
            while not done and not late:
                time.sleep(0.02)
                done, status, use = os.wait4(process.pid, os.WNOHANG)
                late = not done and time.monotonic() > end
        finally:
            # The first process of the PID namespace goes with it, and so everything inside.
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):  # macOS: only a zombie is left
                pass
        if late:
            _, status, use = os.wait4(process.pid, 0)
        process.returncode = os.waitstatus_to_exitcode(status)
        size = log.seek(0, os.SEEK_END)
        cut = size > _LOG_BYTES
        log.seek(max(size - _LOG_BYTES, 0))
        text = log.read().decode("utf-8", errors="replace")
    code = process.returncode
    if late:
        return Outcome("time_limit", None, text, f"{limits.wall_s:g} s", cut)
    if code in (-signal.SIGKILL, 128 + signal.SIGKILL, 128 + signal.SIGXCPU):
        return Outcome(*_which_limit(code, use, limits), text, _used(use, limits), cut)
    return Outcome("done" if code == 0 else "failed", code, text, cut=cut)


def _which_limit(code: int, use: Any, limits: Limits) -> tuple[Status, int]:
    """Nothing says why a program was killed, so it is told from what it had used."""
    if code == 128 + signal.SIGXCPU or use.ru_utime + use.ru_stime >= 0.95 * _cpu_s(limits):
        return "processor_limit", code
    return ("memory_limit" if _peak_mb(use) >= 0.5 * limits.memory_mb else "killed"), code


def _cpu_s(limits: Limits) -> int:
    return int(limits.wall_s * 8)


def _peak_mb(use: Any) -> float:
    return use.ru_maxrss * (1 if sys.platform == "darwin" else 1024) / 1e6


def _used(use: Any, limits: Limits) -> str:
    return (
        f"at least {_peak_mb(use):.0f} of {limits.memory_mb} MB of memory, "
        f"{use.ru_utime + use.ru_stime:.0f} of {_cpu_s(limits)} s of processor time"
    )


# -- the two ways in --------------------------------------------------------------

_BLENDER_OPTIONS = (
    "-b",
    "--offline-mode",
    "--factory-startup",
    "--disable-autoexec",
    "--python-exit-code",
    "1",
    "-P",
)


def run_library(box: Path, needs_blender: bool, limits: Limits | None = None) -> Outcome:
    """Library operations. They are reviewed code, so they may run without a sandbox."""
    limits = limits or Limits()
    if blender() is None:
        if needs_blender:
            raise NoSandbox("this operation needs Blender, which is not installed here")
        return _run([sys.executable, "-I", str(STUDIO / "run.py"), str(box)], limits)
    if contained():
        return run_contained(
            box, ["/blender/blender", *_BLENDER_OPTIONS, "/studio/modeler/run.py", "--", "/work"], limits
        )
    return _run(
        [str(blender()), *_BLENDER_OPTIONS, str(STUDIO / "run.py"), "--", str(box)], limits
    )


def scripts_allowed() -> bool:
    return contained() or os.environ.get(UNSAFE) == "1"


def run_script(box: Path, limits: Limits | None = None) -> Outcome:
    """The agent's own code, ``box/script.py``. Refused where it cannot be contained."""
    limits = limits or Limits()
    screen((box / "script.py").read_text(encoding="utf-8"))
    if contained():
        return run_contained(
            box, ["/blender/blender", *_BLENDER_OPTIONS, "/studio/modeler/run.py", "--", "/work"], limits
        )
    if os.environ.get(UNSAFE) != "1":
        raise NoSandbox("an agent's script cannot be contained on this machine")
    if blender() is not None:
        command = [str(blender()), *_BLENDER_OPTIONS, str(STUDIO / "run.py"), "--", str(box)]
    else:
        command = [sys.executable, "-I", str(STUDIO / "run.py"), str(box)]
    return _run(command, limits)


# -- a first look at a script -------------------------------------------------------

#: What a modelling script has a use for.
IMPORTS = frozenset(
    {"bmesh", "bpy", "collections", "dataclasses", "functools", "heapq", "itertools", "math",
     "mathutils", "numpy", "random", "statistics", "workshop"}
)  # fmt: skip
_NAMES = frozenset({"__import__", "compile", "eval", "exec", "open", "globals", "breakpoint", "input"})
MAX_SCRIPT_BYTES = 40_000


def screen(code: str) -> None:
    """Refuse a script that plainly reaches for something else.

    This is not the protection: a list of words does not contain Python
    (docs/research/08-blender-studio.md). It tells an honest agent early what will not work.
    """
    if len(code.encode()) > MAX_SCRIPT_BYTES:
        raise ScriptRefused("the script is too long")
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError, RecursionError) as error:
        raise ScriptRefused(f"not valid Python (line {getattr(error, 'lineno', None)})") from None
    for node in ast.walk(tree):
        wanted: list[str] = []
        if isinstance(node, ast.Import):
            wanted = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            wanted = [node.module or "."]
        for name in wanted:
            if name.partition(".")[0] not in IMPORTS:
                raise ScriptRefused(f"line {node.lineno}: only {', '.join(sorted(IMPORTS))} can be imported")
        if isinstance(node, ast.Name) and node.id in _NAMES:
            raise ScriptRefused(f"line {node.lineno}: '{node.id}' is not available")
        if isinstance(node, ast.Attribute) and node.attr.startswith("__"):
            raise ScriptRefused(f"line {node.lineno}: names that start with '__' are not available")


if __name__ == "__main__":  # python -m trasluz.modeler.sandbox: tells the operator what works here
    problem = obstacle()
    print("The sandbox works here." if problem is None else f"No sandbox, so no scripts: {problem}")
    raise SystemExit(0 if problem is None else 1)
