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

from trasluz.skills import load_skill
from trasluz.tools import Registry

from .chat import AUDIT_FILE, ChatRefused, Chats, no_build
from .files import AuditLog
from .store import AUDIT_TOOLS, Store, UnknownStudy

SKILL = "model-auditor"
#: Under the data directory, beside the one of the chat: two sessions cannot share one.
EXCHANGE_FOLDER = "standin-auditor"
_TASK = """\
You are the second agent. Another agent worked on copies of a 3D model and handed in a version. \
Audit it now, by the instructions below. This message comes from the application; no person reads \
your answer, only your decisions count.

The report_id is {report_id}. You have two tools, audit_get and audit_decide; list_studies is not \
offered here and not needed. Call audit_get, then audit_decide once for every part. Then answer \
with one short sentence.

{skill}"""
_REST = """\
These parts have no decision yet: {parts}. Decide on them with audit_decide."""
#: How often the auditor is told about parts it left out.
_REMINDERS = 2


class _Audit:
    def __init__(self) -> None:
        self.stopped = False
        self.left: list[str] | None = None
        """Parts without a decision; None while nothing was decided."""
        self.error: str | None = None


class Auditors:
    """At most one audit per study."""

    def __init__(self, store: Store, chats: Chats, log: AuditLog, exchange_dir: Path):
        self._store = store
        self._chats = chats
        self._log = log
        self._exchange_dir = exchange_dir
        self._lock = threading.Lock()
        self._running: dict[str, _Audit] = {}

    def running(self, study_id: str) -> bool:
        return study_id in self._running

    def start(self, study_id: str) -> None:
        """Returns at once. The consent and the provider are those of the chat."""
        state = self._chats.state(study_id)
        if state != "ready":
            raise ChatRefused(state)
        with self._lock:
            if study_id in self._running:
                raise ChatRefused("audit_running")
            audit = self._running[study_id] = _Audit()
            self._store.update(study_id, audit={"state": "running"})
        self._log("model_audit_started", study=study_id)
        threading.Thread(
            target=self._run, args=(study_id, audit), name="auditor", daemon=True
        ).start()

    def handed_in(self, study_id: str) -> None:
        """After the agent in the chat handed in a version. What keeps the audit from starting
        is written down, and never ends the conversation."""
        try:
            self.start(study_id)
        except ChatRefused as refused:
            if refused.code != "audit_running":
                failed = {"state": "failed", "reason": refused.code}
                self._store.update(study_id, audit=failed)

    def stop(self, study_id: str) -> None:
        """It ends at its next event. What it had decided until then stays."""
        with self._lock:
            audit = self._running.pop(study_id, None)
            if audit is None:
                return
            audit.stopped = True
            with contextlib.suppress(UnknownStudy):
                self._store.update(study_id, audit={"state": "failed", "reason": "stopped"})
        self._log("model_audit_ended", study=study_id, state="stopped")

    def stop_all(self) -> None:
        for study_id in list(self._running):
            self.stop(study_id)

    def _run(self, study_id: str, audit: _Audit) -> None:
        try:
            self._ask(study_id, audit)
        except ChatRefused as refused:
            audit.error = refused.code
        except Exception as error:  # noqa: BLE001 - its text could quote a request or a key
            audit.error = "internal_error"
            with contextlib.suppress(Exception):
                workspace = self._store.workspace(study_id)
                workspace.log_error("auditor", RuntimeError(type(error).__name__))
        done = audit.left == []
        outcome = {"state": "done"} if done else {"state": "failed"}
        if not done:
            outcome["reason"] = audit.error or "not_finished"
        with self._lock:
            if self._running.get(study_id) is not audit:
                return  # stopped, and maybe another one runs by now
            del self._running[study_id]
            with contextlib.suppress(UnknownStudy):
                self._store.update(study_id, audit=outcome)
        self._log("model_audit_ended", study=study_id, **outcome)

    def _ask(self, study_id: str, audit: _Audit) -> None:
        workspace = self._store.workspace(study_id)
        policy = workspace.config.policy.model_copy(update={"enabled": AUDIT_TOOLS})
        registry = Registry(
            workspace,
            session=workspace.session(f"audit-{secrets.token_hex(6)}"),
            policy=policy,
            caller="trasluz-app auditor",
            runner=no_build,
            rendered_by="service",
        )
        report_id = registry.session.issue("rp", self._store.get(study_id).run)
        session = self._chats.agent.ChatSession(
            registry,
            self._chats.config(self._exchange_dir),
            language="en",
            audience="clinician",
            audit_path=workspace.private / AUDIT_FILE,
            max_result_bytes=200_000,
        )
        text = _TASK.format(report_id=report_id, skill=load_skill(SKILL))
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
