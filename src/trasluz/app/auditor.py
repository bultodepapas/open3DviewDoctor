"""The second agent: it looks at what the agent in the chat handed in, and can only take away.

It gets a session of its own with the tools ``audit_get`` and ``audit_decide``, the skill
``model-auditor`` and nothing else: no word of the conversation, and no word of its own reaches a
person or the other agent. What it decides is a code per part, which the tool layer applies. Here
is only when it runs and whether it finished.
"""

from __future__ import annotations

import contextlib
import secrets
import threading
from pathlib import Path
from typing import Any

from trasluz.tools import Registry

from .chat import AUDIT_FILE, ChatRefused, Chats, no_build
from .files import AuditLog
from .store import AUDIT_TOOLS, Store, UnknownStudy

#: Under the data directory, beside the one of the chat: two sessions cannot share one.
EXCHANGE_FOLDER = "standin-auditor"
#: Who the auditor is and how it works is in the instructions of its session (role="auditor").
_TASK = """\
This message comes from the application. A version was handed in. Audit it now. The report_id is \
{report_id}."""
_REST = """\
These parts have no decision yet: {parts}. Decide on them with audit_decide."""
#: How often the auditor is told about parts it left out.
_REMINDERS = 2


Key = tuple[str, int]


class _Audit:
    def __init__(self) -> None:
        self.stopped = False
        self.left: list[str] | None = None
        """Parts without a decision; None while nothing was decided."""
        self.error: str | None = None


class Auditors:
    """At most one audit per run of a study. ``Key`` is the study and the number of the run."""

    def __init__(self, store: Store, chats: Chats, log: AuditLog, exchange_dir: Path):
        self._store = store
        self._chats = chats
        self._log = log
        self._exchange_dir = exchange_dir
        self._lock = threading.Lock()
        self._running: dict[Key, _Audit] = {}

    def running(self, study_id: str, run: int) -> bool:
        return (study_id, run) in self._running

    def start(self, study_id: str, run: int) -> None:
        """Returns at once. The consent and the provider are those of the chat."""
        key = (study_id, run)
        state = self._chats.state(*key)
        if state != "ready":
            raise ChatRefused(state)
        with self._lock:
            if key in self._running:
                raise ChatRefused("audit_running")
            audit = self._running[key] = _Audit()
            self._store.update(*key, audit={"state": "running"})
        self._log("model_audit_started", study=study_id, run=run)
        threading.Thread(target=self._run, args=(key, audit), name="auditor", daemon=True).start()

    def handed_in(self, study_id: str, run: int) -> None:
        """After the agent in the chat handed in a version. What keeps the audit from starting
        is written down, and never ends the conversation."""
        try:
            self.start(study_id, run)
        except ChatRefused as refused:
            if refused.code != "audit_running":
                failed = {"state": "failed", "reason": refused.code}
                self._store.update(study_id, run, audit=failed)

    def stop(self, study_id: str, run: int | None = None) -> None:
        """It ends at its next event. What it had decided until then stays. Without a number: the
        audits of every run of the study."""
        for key in list(self._running):
            if key[0] == study_id and run in (None, key[1]):
                self._stop(key)

    def _stop(self, key: Key) -> None:
        with self._lock:
            audit = self._running.pop(key, None)
            if audit is None:
                return
            audit.stopped = True
            with contextlib.suppress(UnknownStudy):
                self._store.update(*key, audit={"state": "failed", "reason": "stopped"})
        self._log("model_audit_ended", study=key[0], run=key[1], state="stopped")

    def stop_all(self) -> None:
        for key in list(self._running):
            self._stop(key)

    def _run(self, key: Key, audit: _Audit) -> None:
        try:
            self._ask(key, audit)
        except ChatRefused as refused:
            audit.error = refused.code
        except Exception as error:  # noqa: BLE001 - its text could quote a request or a key
            audit.error = "internal_error"
            with contextlib.suppress(Exception):
                workspace = self._store.workspace(*key)
                workspace.log_error("auditor", RuntimeError(type(error).__name__))
        done = audit.left == []
        outcome = {"state": "done"} if done else {"state": "failed"}
        if not done:
            outcome["reason"] = audit.error or "not_finished"
        with self._lock:
            if self._running.get(key) is not audit:
                return  # stopped, and maybe another one runs by now
            del self._running[key]
            with contextlib.suppress(UnknownStudy):
                self._store.update(*key, audit=outcome)
        self._log("model_audit_ended", study=key[0], run=key[1], **outcome)

    def _ask(self, key: Key, audit: _Audit) -> None:
        workspace = self._store.workspace(*key)
        policy = workspace.config.policy.model_copy(update={"enabled": AUDIT_TOOLS})
        registry = Registry(
            workspace,
            session=workspace.session(f"audit-{secrets.token_hex(6)}"),
            policy=policy,
            caller="trasluz-app auditor",
            runner=no_build,
            rendered_by="service",
        )
        report_id = registry.session.issue("rp", self._store.get(*key).run)
        session = self._chats.agent.ChatSession(
            registry,
            self._chats.config(self._exchange_dir),
            role="auditor",
            audit_path=workspace.private / AUDIT_FILE,
            max_result_bytes=200_000,
        )
        text = _TASK.format(report_id=report_id)
        try:
            for _ in range(1 + _REMINDERS):
                if audit.stopped:
                    return
                self._listen(session.send(text), audit)
                if audit.error or audit.left == []:
                    return
                if audit.left is None:  # it decided nothing at all
                    return
                text = _REST.format(parts=", ".join(audit.left))
        finally:
            session.close()

    @staticmethod
    def _listen(turn: Any, audit: _Audit) -> None:
        with contextlib.closing(turn) as events:
            for event in events:
                if audit.stopped:
                    return
                if event.kind == "error":
                    audit.error = event.data.get("reason", "internal_error")
                elif (
                    event.kind == "tool_result"
                    and event.data["name"] == "audit_decide"
                    and event.data["ok"]
                ):
                    audit.left = event.data["result"]["not_yet"]


__all__ = ["EXCHANGE_FOLDER", "Auditors"]
