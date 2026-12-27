"""How much memory a stack needs, and how much this machine can give.

The estimate is made from the headers, before any pixel is read. It covers what ingest holds at
the same time: our array and the second reader's. Later stages are not part of it.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from .discover import Limits
from .frames import Frame

GIB = 1 << 30
#: Share of the free memory that one stack may take. The rest is for the system and for what the
#: estimate leaves out: one decoded slice, the compressor, the interpreter.
_SHARE = 0.8
#: Without a figure for free memory, as on macOS, this share of the installed memory is used.
_SHARE_OF_INSTALLED = 0.6
_INT16 = (-32768, 32767)
_STORED = 2


def _value_range(f: Frame) -> tuple[float, float]:
    ends = [f.slope * v + f.intercept for v in f.stored_range]
    return min(ends), max(ends)


def is_integral(frames: list[Frame]) -> bool:
    return all(f.slope == 1.0 and f.intercept.is_integer() for f in frames)


def bytes_needed(frames: list[Frame], *, second_reader: bool) -> int:
    """Peak bytes for reading the stack.

    Our array starts at two bytes a voxel for whole numbers and is widened only when a value asks
    for it, which :func:`~trasluz.ingest.pixels.load_volume` checks again. The second reader goes
    by the range the header allows. While it reads, it was measured to hold about two bytes a voxel
    more: the stored pixels themselves.
    """
    voxels = sum(f.rows * f.cols for f in frames)
    integral = is_integral(frames)
    ours = 2 if integral else 4
    if not second_reader:
        return voxels * ours
    low = min(_value_range(f)[0] for f in frames)
    high = max(_value_range(f)[1] for f in frames)
    fits = _INT16[0] <= low and high <= _INT16[1] or 0 <= low and high <= 65535
    theirs = 2 if integral and fits else 4
    return voxels * (ours + theirs + _STORED)


def bytes_allowed(limits: Limits) -> int | None:
    """What one stack may take on this machine, or None when nothing is known about it."""
    if limits.max_memory_bytes is not None:
        return limits.max_memory_bytes
    free = [n for n in (_free_on_linux(), _left_in_cgroup(), _left_in_address_space()) if n]
    if free:
        return int(min(free) * _SHARE)
    try:
        installed = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (AttributeError, OSError, ValueError):
        return None
    return int(installed * _SHARE_OF_INSTALLED) if installed > 0 else None


def _kib_field(path: str, name: str) -> int | None:
    try:
        for line in Path(path).read_text(encoding="ascii", errors="replace").splitlines():
            if line.startswith(name + ":"):
                return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    return None


def _free_on_linux() -> int | None:
    return _kib_field("/proc/meminfo", "MemAvailable")


def _left_in_cgroup(root: str = "/sys/fs/cgroup") -> int | None:
    """What a container may still take. Page cache that can be dropped counts as free."""
    try:
        limit = Path(root, "memory.max").read_text(encoding="ascii").strip()
        if limit == "max":
            return None
        used = int(Path(root, "memory.current").read_text(encoding="ascii"))
        stat = Path(root, "memory.stat").read_text(encoding="ascii").split()
        cache = int(stat[stat.index("inactive_file") + 1]) if "inactive_file" in stat else 0
        return max(1, int(limit) - used + cache)
    except (OSError, ValueError, IndexError):
        return None


def _left_in_address_space() -> int | None:
    """What a limit set with ``ulimit -v`` or ``prlimit --as`` leaves, on Linux."""
    if not sys.platform.startswith("linux"):
        return None
    import resource

    limit, _ = resource.getrlimit(resource.RLIMIT_AS)
    if limit == resource.RLIM_INFINITY:
        return None
    return max(1, limit - (_kib_field("/proc/self/status", "VmSize") or 0))
