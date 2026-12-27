"""What a run can find out about the program and the machine it runs on.

Nothing here may fail a run: what cannot be found out is "unknown" or None. Nothing here reads a
host name, a user name or a network address.
"""

from __future__ import annotations

import os
import platform
import subprocess
from functools import cache
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from trasluz import __version__

from .hashing import sha256_bytes, sha256_file
from .making import Machine, Program

PACKAGE = Path(__file__).resolve().parents[1]
#: The parts of the package that a run goes through. ``tests/run`` checks that none is missing.
SHAPES_A_RESULT = (
    "__init__.py", "run.py", "core", "design", "explain", "export", "fuse", "ingest", "mesh",
    "prepare", "segment", "triage", "verify",
)  # fmt: skip
#: Libraries whose version can change a result.
LIBRARIES = (
    "nibabel", "numpy", "pydicom", "pylibjpeg", "pylibjpeg-openjpeg", "python-gdcm", "scipy",
    "SimpleITK", "vtk",
)  # fmt: skip
_GIB = 1 << 30


@cache
def program() -> Program:
    """Read once per process: the files may change on disk while a service goes on running."""
    checkout = _checkout()
    return Program(
        version=__version__,
        revision=(checkout and _revision(checkout)) or "unknown",
        uncommitted_changes=_uncommitted(checkout) if checkout else None,
        source_sha256=_source_hash(),
        libraries={name: _version(name) for name in LIBRARIES},
    )


def _version(name: str) -> str:
    try:
        return version(name)
    except PackageNotFoundError:
        return "unknown"


def _source_hash(package: Path = PACKAGE) -> str:
    found = []
    for name in SHAPES_A_RESULT:
        at = package / name
        for path in sorted(at.rglob("*")) if at.is_dir() else [at]:
            if path.is_file() and "__pycache__" not in path.parts and path.name[0] != ".":
                found.append(f"{path.relative_to(package).as_posix()} {sha256_file(path)}")
    return sha256_bytes("\n".join(found).encode())


# -- the checkout ----------------------------------------------------------------


def _checkout(package: Path = PACKAGE) -> Path | None:
    """The root of the checkout this package lies in as ``src/trasluz``; None if installed."""
    root = package.parents[1]
    return root if package.parent.name == "src" and (root / ".git").exists() else None


def _revision(root: Path) -> str | None:
    """Read from the files, so that it works without the ``git`` program."""
    try:
        folder = root / ".git"
        if folder.is_file():  # a linked worktree
            folder = root / folder.read_text(encoding="utf-8").removeprefix("gitdir:").strip()
        head = (folder / "HEAD").read_text(encoding="utf-8").strip()
        if not head.startswith("ref:"):
            return _as_commit(head)
        name = head.removeprefix("ref:").strip()
        common = folder / "commondir"
        shared = folder / common.read_text(encoding="utf-8").strip() if common.is_file() else folder
        for place in (folder, shared):
            if (place / name).is_file():
                return _as_commit((place / name).read_text(encoding="utf-8").strip())
        for line in (shared / "packed-refs").read_text(encoding="utf-8").splitlines():
            if line.endswith(f" {name}"):
                return _as_commit(line.split()[0])
    except (OSError, ValueError):
        pass
    return None


def _as_commit(text: str) -> str | None:
    return text if len(text) in (40, 64) and set(text) <= set("0123456789abcdef") else None


def _uncommitted(root: Path) -> bool | None:
    said = _output(
        ["git", "--no-optional-locks", "-C", str(root), "status", "--porcelain", "--", "src/trasluz"]
    )
    return None if said is None else bool(said.strip())


def _output(command: list[str]) -> str | None:
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=20, check=False)
    except (OSError, subprocess.SubprocessError, UnicodeDecodeError):
        return None
    return done.stdout if done.returncode == 0 else None


# -- the machine -------------------------------------------------------------------


def machine(*, threads: int | None = None, gpu: dict | None = None) -> Machine:
    """``gpu``: name, driver and total_mb as the model's environment reported them, if it used one."""
    gpu = gpu or {}
    return Machine(
        cpu=_cpu(),
        cores=os.cpu_count(),
        threads=threads,
        memory_gb=_memory_gb(),
        system=f"{platform.system()} {platform.machine()}".strip() or "unknown",
        gpu=gpu.get("name"),
        gpu_memory_mb=gpu.get("total_mb"),
        gpu_driver=gpu.get("driver"),
    )


@cache
def _cpu() -> str:
    try:
        for line in Path("/proc/cpuinfo").read_text("utf-8", errors="replace").splitlines():
            if line.lower().startswith("model name"):
                return line.split(":", 1)[1].strip()
    except (OSError, IndexError):
        pass
    if platform.system() == "Darwin":
        said = _output(["/usr/sbin/sysctl", "-n", "machdep.cpu.brand_string"])
        if said and said.strip():
            return said.strip()
    return platform.processor() or "unknown"


def _memory_gb(cgroup: Path = Path("/sys/fs/cgroup/memory.max")) -> float | None:
    try:
        size = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (AttributeError, OSError, ValueError):
        return None
    try:
        size = min(size, int(cgroup.read_text(encoding="ascii")))
    except (OSError, ValueError):  # no limit, or no such file
        pass
    return round(size / _GIB, 1) if size > 0 else None
