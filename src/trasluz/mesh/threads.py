"""How many threads the mesh stage and gate 5 use. Results never depend on it."""

from __future__ import annotations

import os
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor

from vtkmodules.vtkCommonCore import vtkSMPTools

_LIMIT = 8


def worker_count() -> int:
    """At most 8, and at most ``TRASLUZ_THREADS`` when that is set."""
    wanted = int(os.environ.get("TRASLUZ_THREADS", _LIMIT))
    return max(1, min(wanted, os.cpu_count() or 1))


def use_vtk_threads() -> None:
    """VTK's wheels start with a sequential back end; this one needs no extra library."""
    if vtkSMPTools.GetBackend() == "Sequential" and worker_count() > 1:
        vtkSMPTools.SetBackend("STDThread")
        vtkSMPTools.Initialize(worker_count())


def in_threads[A, B](function: Callable[[A], B], items: Iterable[A]) -> list[B]:
    """Like ``map``, in order. Useful for numpy work, which releases the interpreter lock."""
    items = list(items)
    if worker_count() == 1 or len(items) < 2:
        return [function(i) for i in items]
    with ThreadPoolExecutor(worker_count()) as pool:
        return list(pool.map(function, items))
