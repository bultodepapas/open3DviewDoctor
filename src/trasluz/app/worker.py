"""The queue: one job at a time, each in a process of its own, oldest first. A job is one run of a
study, and works in the folder of that run."""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

import trasluz

from .files import AuditLog, now, private_folder, read_json
from .job import ABOUT, JOB_FOLDER, OUTCOME, open_orders
from .store import ENDED, TASKS, Store, Study, UnknownStudy, WrongState, has_result

#: The same as ``python -m trasluz.app.job``, which would load that module twice.
_JOB = "import sys; from trasluz.app.job import main; sys.exit(main())"
_LOOK_EVERY_S = 0.5
WORK_FOLDER = "work"
#: The segmentation opens sockets some 52 characters below this folder, and the system refuses a
#: socket whose path has more than 104 (macOS) or 108 (Linux).
_LONGEST_WORK_PATH = 50
#: A job has run to its end in these states, so the files are there and nobody is waiting.
_BUILT = ("complete", "stopped", "refused", "failed")
#: Time for a stopped job to end its own children before it is killed.
_GRACE_S = 15


class Worker(threading.Thread):
    def __init__(self, store: Store, audit: AuditLog):
        super().__init__(name="worker", daemon=True)
        self._store = store
        self._audit = audit
        self._wake = threading.Event()
        self._closing = threading.Event()
        self._lock = threading.Lock()
        #: Study and number of the run, and its process.
        self._current: tuple[tuple[str, int], subprocess.Popen] | None = None
        self._cancelled: set[tuple[str, int]] = set()

    def wake(self) -> None:
        self._wake.set()

    def run(self) -> None:
        while not self._closing.is_set():
            self._wake.clear()
            job = self._next()
            if job is None:
                self._wake.wait()
                continue
            what, study = job
            try:
                {"build": self._build, "orders": self._orders, "describe": self._describe}[what](
                    study
                )
            except (UnknownStudy, WrongState):
                continue  # deleted or cancelled in the meantime

    def _next(self) -> tuple[str, Study] | None:
        studies = self._store.all_runs()
        queued = [s for s in studies if s.state == "queued"]
        if queued:
            return "build", min(queued, key=lambda s: (s.queued or "", s.number))
        ordered = [s for s in studies if s.orders]
        if ordered:
            return "orders", ordered[-1]
        # Built by a version that did not describe studies. A build does it by itself.
        plain = [s for s in self._store.all() if s.about is None and s.state in _BUILT]
        return ("describe", plain[0]) if plain else None

    # -- the kinds of job ---------------------------------------------------

    def _build(self, study: Study) -> None:
        folder = self._store.run_folder(*study.key)
        if has_result(folder):
            return self._built_before(study, folder)
        self._store.update(
            *study.key,
            only=("queued",),
            state="running",
            started=now(),
            finished=None,
            error=None,
            result=None,
            pictures=None,
            run=None,
        )
        self._audit("job_started", study=study.id, run=study.run_number)
        # What is there besides a result must not be taken for a part of this one.
        for name in ("private", "images", JOB_FOLDER):
            shutil.rmtree(folder / name, ignore_errors=True)
        task = ["--task", TASKS[study.scan]] if study.scan else []
        if study.recipe:
            # Only bounded settings cross into the job, never an imported name or instructions.
            task.extend(["--reconstruction", study.recipe.reconstruction.model_dump_json()])
            if study.recipe.blender.looks:
                task.extend(["--studio", study.recipe.blender.model_dump_json()])
        code = self._run(study.key, "build", task, self._take_over)
        said = read_json(folder / JOB_FOLDER / OUTCOME) or {}
        self._store.update(
            *study.key, finished=now(), **self._ending(study.key, code, said), **_about(folder)
        )
        ended = self._store.get(*study.key)
        self._audit(
            "job_ended",
            study=study.id,
            run=study.run_number,
            state=ended.state,
            error=(ended.error or {}).get("kind"),
            pictures=(ended.pictures or {}).get("state"),
        )

    def _built_before(self, study: Study, folder: Path) -> None:
        """A run that waits and has a result already: its record was put back to an earlier state.
        A build would begin by removing what is there, with every version an agent made of it, so
        the record says again how the job ended. A new run is made with "process again"."""
        said = read_json(folder / JOB_FOLDER / OUTCOME) or {}
        ended = self._ending(study.key, 1, said if said.get("state") in ENDED else {})
        self._store.update(*study.key, only=("queued",), finished=now(), **ended)
        self._audit("job_not_repeated", study=study.id, run=study.run_number, state=ended["state"])

    def _ending(self, key: tuple[str, int], code: int, said: dict[str, Any]) -> dict[str, Any]:
        """The last state of a job, whatever it managed to say before it ended."""
        with self._lock:
            cancelled = key in self._cancelled
            self._cancelled.discard(key)
        fields = _facts(said)
        state = said.get("state")
        if state is None:
            if cancelled:
                return {**fields, "state": "cancelled"}
            kind = "interrupted" if self._closing.is_set() else "crashed"
            error = {"kind": kind}
            if code < 0 and kind == "crashed":
                error["detail"] = signal.Signals(-code).name
            return {**fields, "state": "failed", "error": error}
        if (fields.get("pictures") or {}).get("state") == "running":  # the model is there
            fields["pictures"] = {
                "state": "failed",
                "reason": "cancelled" if cancelled else "interrupted",
            }
        return {**fields, "state": state}

    def _take_over(self, key: tuple[str, int]) -> None:
        """While it runs: a finished model can be opened before its pictures are ready."""
        folder = self._store.run_folder(*key)
        fields = _facts(read_json(folder / JOB_FOLDER / OUTCOME) or {}) | _about(folder)
        study = self._store.get(*key)
        if any(getattr(study, k) != v for k, v in fields.items()):
            self._store.update(*key, **fields)

    def _orders(self, study: Study) -> None:
        folder = self._store.run_folder(*study.key)
        self._store.update(*study.key, orders=False)  # one that arrives now sets it again
        if not open_orders(folder):
            return
        self._audit("pictures_started", study=study.id, run=study.run_number)
        code = self._run(study.key, "orders", [], lambda _: None)
        self._audit("pictures_ended", study=study.id, run=study.run_number, ok=code == 0)

    def _describe(self, study: Study) -> None:
        folder = self._store.run_folder(*study.key)
        self._run(study.key, "describe", [], lambda _: None)
        if not self._closing.is_set():  # a job that said nothing is not asked again and again
            self._store.update(study.id, **({"about": {}} | _about(folder)))

    # -- the process --------------------------------------------------------------

    def _run(self, key: tuple[str, int], what: str, more: list[str], look) -> int:
        folder = self._store.run_folder(*key)
        job = private_folder(folder / JOB_FOLDER)
        # The package may be on the path of this process only, not installed.
        source = str(Path(trasluz.__file__).resolve().parents[1])
        work = self._work_folder()
        paths = [source, *filter(None, [os.environ.get("PYTHONPATH")])]
        with open(job / "log.txt", "ab") as log:
            process = subprocess.Popen(
                [sys.executable, "-c", _JOB, what, str(folder), *more],
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                env={
                    **os.environ,
                    "PYTHONPATH": os.pathsep.join(paths),
                    "TRASLUZ_LAB_WORK": str(work),
                },
                cwd=job,
                start_new_session=True,
            )
        with self._lock:
            self._current = (key, process)
            if self._closing.is_set() or key in self._cancelled:
                _signal(process, signal.SIGTERM)
        try:
            while True:
                try:
                    return process.wait(_LOOK_EVERY_S)
                except subprocess.TimeoutExpired:
                    look(key)
        finally:
            with self._lock:
                self._current = None
            _end(process)
            shutil.rmtree(work, ignore_errors=True)

    def _work_folder(self) -> Path:
        """For the copies of the images that the segmentation makes. They are removed here,
        because a job that is ended cannot do it, and one that lost its power did not."""
        work = self._store.root.parent / WORK_FOLDER
        shutil.rmtree(work, ignore_errors=True)
        if len(str(work)) > _LONGEST_WORK_PATH:
            return Path(tempfile.mkdtemp(prefix="trasluz-", dir="/var/tmp"))
        return private_folder(work)

    def cancel(self, study_id: str, run: int | None = None) -> None:
        """Takes a run out of the queue, or stops its job."""
        with self._store.lock:
            study = self._store.get(study_id, run)
            if study.state == "queued":
                self._store.update(*study.key, state="cancelled", finished=now())
                return
            if study.state != "running":
                raise WrongState(study.state)
            with self._lock:
                self._cancelled.add(study.key)
                current = self._current
        if current and current[0] == study.key:
            threading.Thread(target=_end, args=(current[1],), daemon=True).start()

    def busy_with(self, study_id: str, run: int | None = None) -> bool:
        """Whether a job works on this run; without a number, on any run of the study."""
        with self._lock:
            at, number = self._current[0] if self._current else (None, None)
        return at == study_id and run in (None, number)

    def close(self) -> None:
        """Stops the running job and the queue. Queued studies stay queued for the next start."""
        self._closing.set()
        self._wake.set()
        with self._lock:
            current = self._current
        if current:
            _end(current[1])
        if self.is_alive():
            self.join(_GRACE_S + 5)


def _facts(said: dict[str, Any]) -> dict[str, Any]:
    return {k: said[k] for k in ("result", "run", "error", "pictures") if k in said}


def _about(folder: Path) -> dict[str, Any]:
    """What the job read from the headers, once it has."""
    about = read_json(folder / JOB_FOLDER / ABOUT)
    return {} if about is None else {"about": about}


def _signal(process: subprocess.Popen, number: int) -> bool:
    """To the whole group of a job. False if nothing is left of it."""
    try:
        os.killpg(process.pid, number)
    except (ProcessLookupError, PermissionError):  # macOS answers so for a group of ended ones
        return False
    return True


def _end(process: subprocess.Popen) -> None:
    """Ends a job with everything it started. First it is asked to: the segmentation runner has the
    model in a process group of its own, which only the runner can end. Then it is killed."""
    until = time.monotonic() + _GRACE_S
    _signal(process, signal.SIGTERM)
    while time.monotonic() < until:
        process.poll()  # a process that has ended stays in its group until somebody asks
        if not _signal(process, 0):
            return
        time.sleep(0.05)
    _signal(process, signal.SIGKILL)
    process.wait()
