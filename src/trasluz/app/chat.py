"""The chat about one run of a study: turns run in the background, the page reads what happened as events.

The loop, the providers and the check of what a model says are ``trasluz.agent``. This module
decides who may be asked, puts a person between the model and every order that needs one, and
holds back a text that did not pass the check. Conversations are kept in memory only.
"""

from __future__ import annotations

import contextlib
import importlib
import re
import secrets
import threading
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

from trasluz.modeler import sandbox
from trasluz.tools import FileApprovals, Registry, TextApprovals
from trasluz.tools.context import RunRequest
from trasluz.tools.wording import own

from .files import AuditLog, private_folder
from .settings import Settings
from .store import MODEL_TOOLS, Store, Study

AUDIT_FILE = "chat-audit.jsonl"
_ORDERS = ("render_view", "render_context", "render_look", "render_turntable")
_MAX_CHATS = 20
#: A sentence of this length or more, repeated word for word, is taken as a quotation.
_QUOTED = 30
#: For the button "test the connection". A chat waits as long as the loop's own default.
TEST_TIMEOUT_S = 30.0
#: Work on a model takes many small steps, and its answers list every number of every part.
_MODELLING = {"max_tool_rounds": 40, "max_result_bytes": 200_000}
_MODELLING_CALLS = 400
#: Before the first message of a conversation in which the agent may work on the model.
_MODELLING_NOTE = """\
[From the application, not from the person: for this study a person has switched on that you may \
work on copies of the model. Do so only if they ask for it. Before your first tool whose name \
begins with model_, call get_skills with the study_id, the report_id and modelling set to \
modeller: only with these do the instructions for modelling this part of the body come. After \
model_submit the application starts the second agent by itself; model_status tells you later what \
it asked for.]

"""


class ChatRefused(RuntimeError):
    """``code`` names the reason; the page has the words."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def load_agent() -> Any | None:
    """``trasluz.agent``, or None where it cannot be used. Everything else works without it."""
    try:
        return importlib.import_module("trasluz.agent")
    except ImportError:
        return None


def no_build(_: RunRequest) -> Any:
    raise RuntimeError("the chat does not build models")  # the tool is not offered either


class Chat:
    """One conversation. ``events`` only grows; a page that comes back reads it from the start."""

    def __init__(
        self,
        session: Any,
        registry: Registry,
        on_order: Callable[[], None],
        *,
        on_hand_in: Callable[[], None] = lambda: None,
        auditing: Callable[[], bool] = lambda: False,
        note: str = "",
        modelling: bool = False,
    ):
        self.name = registry.session.name
        self._session = session
        self._registry = registry
        self._on_order = on_order
        self._on_hand_in = on_hand_in
        self._auditing = auditing
        self._note = note  # goes before the first message
        self._modelling = modelling
        self._changed = threading.Condition()
        self._events: list[dict[str, Any]] = []
        self._busy = False
        self._closed = False
        #: Approval id to what the person said, None while nothing was said.
        self._asked: dict[str, bool | None] = {}
        #: Approval id to the tool it is about.
        self._tools: dict[str, str] = {}
        #: Approval id of a text that no person has approved yet, to its sentences.
        self._unapproved: dict[str, set[str]] = {}
        self._held: list[tuple[str, str]] = []

    # -- what the page reads --------------------------------------------------------

    def after(self, n: int, wait_s: float) -> list[dict[str, Any]]:
        """The events from number ``n`` on; waits up to ``wait_s`` for the first one."""
        with self._changed:
            self._changed.wait_for(lambda: len(self._events) > n or self._closed, wait_s)
            return self._events[n:]

    @property
    def closed(self) -> bool:
        return self._closed

    @property
    def busy(self) -> bool:
        return self._busy

    def close(self) -> None:
        """Ends it. A turn that is still running stops at its next event and ends the session."""
        with self._changed:
            self._closed = True
            running = self._busy
            self._changed.notify_all()
        if not running:
            self._end_session()

    def _end_session(self) -> None:
        try:
            self._session.close()
        except OSError as error:  # a stand-in is told through a file
            self._registry.workspace.log_error("chat", error)

    def _say(self, kind: str, **data: Any) -> None:
        with self._changed:
            self._events.append({"n": len(self._events), "kind": kind, **data})
            self._changed.notify_all()

    # -- turns ------------------------------------------------------------------------

    def send(self, text: str) -> None:
        with self._changed:
            self._begin()
            self._asked.clear()  # writing something else answers an open question with no
        self._say("person", text=text)
        whole, self._note = self._note + text, ""
        self._in_background(lambda: self._session.send(whole))

    def retry(self) -> None:
        with self._changed:
            self._begin()
        self._in_background(lambda: self._session.resume())

    def decide(self, approval_id: str, approved: bool) -> None:
        """Takes a person's answer. The turn goes on once every open question has one."""
        with self._changed:
            if self._busy:
                raise ChatRefused("busy")
            if self._asked.get(approval_id, False) is not None:
                raise ChatRefused("unknown_approval")
            if approved and self._tools.get(approval_id) == "model_submit" and self._auditing():
                # Its decisions must be about the version it was given.
                raise ChatRefused("audit_running")
            approvals = FileApprovals(self._registry.workspace)
            if approved:
                approvals.grant(approval_id)
            else:
                (approvals.folder / f"{approval_id}.json").unlink(missing_ok=True)
            self._asked[approval_id] = approved
            complete = None not in self._asked.values()
            if complete:
                self._begin()
        self._say("decided", approval_id=approval_id, approved=approved)
        if complete:
            self._in_background(self._go_on)

    def _go_on(self) -> Iterator[Any]:
        said = self._asked
        self._asked = {i: False for i, approved in said.items() if approved is False}
        if any(said.values()):
            # Runs what was granted. If something was declined, the session stops here and names
            # it once more, which _pass_on leaves out.
            yield from self._session.resume(True)
        if False in said.values():
            self._asked = {}
            yield from self._session.resume(False)

    def _begin(self) -> None:
        if self._busy or self._closed:
            raise ChatRefused("busy")
        self._busy = True

    def _in_background(self, turn: Callable[[], Iterator[Any]]) -> None:
        def run() -> None:
            try:
                with contextlib.closing(turn()) as events:
                    for event in events:
                        self._pass_on(event.kind, event.data)
                        if self._closed:
                            break
            except Exception as error:  # noqa: BLE001 - its text could quote a request or a key
                self._registry.workspace.log_error("chat", RuntimeError(type(error).__name__))
                self._say("error", code="internal_error", retry=False)
            finally:
                self._asked = {i: v for i, v in self._asked.items() if v is None}
                with self._changed:
                    self._busy = False
                    closed = self._closed
                self._say("done")
                if closed:
                    self._end_session()

        threading.Thread(target=run, name="chat", daemon=True).start()

    def _withheld(self, data: dict[str, Any]) -> None:
        """What the page hears of a text that did not pass the check: how many sentences were not
        accepted, and whether the model is writing the answer again. Never a word of it."""
        bad = [p for p in data["checked"].get("problems", ()) if p["level"] == "withhold"]
        self._say(
            "assistant",
            text=None,
            check="again" if data.get("again") else "withhold",
            sentences=max(1, len({s for p in bad for s in p.get("sentences", ())})),
            final=bool(data.get("final", True)),
            modelling=self._modelling,
        )

    def _assistant(self, text: str, verdict: str) -> None:
        """A text that may not be shown is not sent to the browser at all: a page could only hide
        it. One that quotes a model's text nobody has approved waits for that approval."""
        plain = " ".join(text.split())
        if any(s in plain for sentences in self._unapproved.values() for s in sentences):
            self._held.append((text, verdict))
            return self._say("assistant", text=None, check="held")
        return self._say("assistant", text=text, check=verdict)

    def text_approved(self, approval_id: str) -> None:
        """Shows the answers that waited for this approval only."""
        self._unapproved.pop(approval_id, None)
        held, self._held = self._held, []
        for text, verdict in held:
            self._assistant(text, verdict)

    def _pass_on(self, kind: str, data: dict[str, Any]) -> None:
        """What the page gets of an event: what a person reads, and no tool result."""
        if kind == "assistant_text":
            verdict = data.get("checked", {}).get("verdict", "mark")
            if verdict == "withhold":
                self._withheld(data)
            else:
                self._assistant(data["text"], verdict)
        elif kind == "tool_call":
            self._say("tool", name=data["name"], **_place(data))
        elif kind == "tool_result":
            ok = bool(data.get("ok"))
            error = data.get("error") or {}
            # A modelling step that was refused says why in words of its own.
            why = (error.get("details") or {}).get("reason")
            why = why if isinstance(why, dict) else {}
            self._say(
                "tool_result",
                name=data["name"],
                ok=ok,
                code=why.get("code") or error.get("code"),
                text=why.get("text") or error.get("text"),
                **_place(data),
            )
            if ok and data["name"] in _ORDERS:
                self._on_order()
            handed_in = ok and data["name"] == "model_submit"
            if handed_in and any((data.get("result") or {}).get("counts", {}).values()):
                self._on_hand_in()
            if waiting := dict(_unapproved(data.get("result"))):
                self._unapproved |= waiting
                self._say("text_waiting")
        elif kind == "approval_needed":
            approval_id = data["approval_id"]
            if approval_id in self._asked:
                return  # declined a moment ago, and about to be told so
            self._asked[approval_id] = None
            self._tools[approval_id] = data["name"]
            self._say(
                "approval",
                approval_id=approval_id,
                tool=data["name"],
                arguments=data.get("arguments"),
            )
        elif kind == "error":
            self._say(
                "error",
                code=data.get("reason", "internal_error"),
                text=data.get("text"),
                retry=bool(data.get("retry")),
            )


def _place(data: dict[str, Any]) -> dict[str, int]:
    """Which call of one answer of the model this is, and of how many."""
    return {k: data[k] for k in ("number", "of") if k in data}


def _unapproved(value: Any) -> Iterator[tuple[str, set[str]]]:
    """The texts in a tool result that wait for a person, all of them written by a language model:
    approval id and sentences."""
    if isinstance(value, dict):
        approval = value.get("approval")
        if isinstance(approval, dict) and approval.get("state") == "waiting":
            words = " ".join(_strings({k: v for k, v in value.items() if k in _TEXT_PARTS}))
            sentences = re.split(r"(?<=[.!?])\s+", " ".join(words.split()))
            yield approval["approval_id"], {s for s in sentences if len(s) >= _QUOTED}
        for v in value.values():
            yield from _unapproved(v)
    elif isinstance(value, list):
        for v in value:
            yield from _unapproved(v)


#: Where a tool result holds the wording itself. The rest is fixed text around it.
_TEXT_PARTS = ("text", "summary", "limits", "structures")


def _strings(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict | list):
        for v in value.values() if isinstance(value, dict) else value:
            yield from _strings(v)


class Chats:
    def __init__(
        self,
        store: Store,
        settings: Settings,
        audit: AuditLog,
        exchange_dir: Path,
        on_order: Callable[[str, int], None],
        agent: Any | None,
    ):
        self._store = store
        self._settings = settings
        self._audit = audit
        self._exchange_dir = exchange_dir
        self._on_order = on_order
        #: Set by the server: what happens after a version of the model was handed in, and
        #: whether the second agent is looking at one.
        self.on_hand_in: Callable[[str, int], None] = lambda *_: None
        self.auditing: Callable[[str, int], bool] = lambda *_: False
        self._lock = threading.Lock()
        #: By study and number of the run, as everywhere below.
        self._chats: dict[tuple[str, int], Chat] = {}
        self.agent = agent

    # -- who may be asked ---------------------------------------------------------------

    def state(self, study_id: str, run: int | None = None) -> str:
        """``ready``, or why there is no chat about this run."""
        study = self._store.get(study_id, run)
        if self.agent is None or self._settings.provider is None:
            return "no_provider"
        if study.run is None or study.result is None:
            return "no_result"
        if study.kind == "personal" and self._settings.only_public_data:
            return "provider_not_for_personal"
        if self._settings.recipient not in study.consents:
            return "consent_needed"
        return "ready"

    @property
    def not_for_personal_text(self) -> dict[str, str] | None:
        """The loop's own sentence for a provider that may not have a personal study."""
        return getattr(self.agent, "REASONS", {}).get("personal_data_not_allowed")

    def allow(self, study_id: str, recipient: str) -> None:
        """A person's consent for one study and one receiver, whom the page named."""
        if recipient != self._settings.recipient:
            raise ChatRefused("provider_changed")
        with self._store.lock:
            before = self._store.get(study_id).consents
            self._store.update(
                study_id, consents=[*(r for r in before if r != recipient), recipient]
            )

    def may_model(self, study: Study) -> bool:
        """Whether the switch for the agent's work on the model makes sense for this study."""
        return (
            self.agent is not None
            and self._settings.provider is not None
            and sandbox.workshop_present()
            and bool((study.result or {}).get("has_3d_model"))
        )

    def config(self, exchange_dir: Path | None = None, **more: Any) -> Any:
        """The provider as the loop takes it. ``exchange_dir`` is the folder of a stand-in."""
        p = self._settings.provider
        if self.agent is None or p is None:
            raise ChatRefused("no_provider")
        if p["kind"] == "standin":
            more["exchange_dir"] = private_folder(exchange_dir or self._exchange_dir)
        if p["kind"] == "openai_chatgpt_plan":
            more["account_file"] = self._settings.account_file
        fields = {k: p.get(k) for k in ("kind", "model", "api_key", "base_url")}
        try:
            return self.agent.ProviderConfig(**fields, **more)
        except ValueError:
            raise ChatRefused("settings_do_not_work") from None

    def test(self) -> dict[str, Any]:
        """Asks the provider one question that holds nothing about a study."""
        said = self.agent.test_provider(self.config(timeout_s=TEST_TIMEOUT_S)) if self.agent else {}
        reasons = getattr(self.agent, "REASONS", {})
        return {"ok": bool(said.get("ok")), "text": reasons.get(said.get("reason"))}

    def plan_models(self) -> dict[str, Any]:
        """The models of the signed-in ChatGPT account, or why there is no list."""
        if self.agent is None:
            return {"models": [], "text": None}
        kind = "openai_chatgpt_plan"
        config = self.agent.ProviderConfig(
            kind, self.agent.DEFAULT_MODELS[kind][0], account_file=self._settings.account_file
        )
        try:
            return {"models": self.agent.plan_models(config), "text": None}
        except self.agent.ProviderError as error:
            return {"models": [], "text": self.agent.REASONS[error.reason]}

    # -- conversations --------------------------------------------------------------------

    def get(self, study_id: str, run: int | None = None) -> Chat | None:
        return self._chats.get(self._store.get(study_id, run).key)

    def open(self, study_id: str, run: int | None, language: str, audience: str) -> Chat:
        """The conversation about a run; a new one if there is none."""
        study = self._store.get(study_id, run)
        key = study.key
        state = self.state(*key)
        if state != "ready":
            raise ChatRefused(state)
        with self._lock:
            if key in self._chats:
                return self._chats[key]
            workspace = self._store.workspace(*key)
            modelling = study.modelling and self.may_model(study)
            policy = workspace.config.policy
            if modelling:
                more = {"enabled": (*policy.enabled, *MODEL_TOOLS), "max_calls": _MODELLING_CALLS}
                policy = policy.model_copy(update=more)
            registry = Registry(
                workspace,
                policy=policy,
                session=workspace.session(f"chat-{secrets.token_hex(6)}"),
                caller="trasluz-app chat",
                approver=FileApprovals(workspace),
                runner=no_build,
                rendered_by="service",
            )
            session = self.agent.ChatSession(
                registry,
                self.config(),
                language=language,
                audience=audience,
                audit_path=workspace.private / AUDIT_FILE,
                **(_MODELLING if modelling else {}),
            )
            for old in list(self._chats)[: max(0, len(self._chats) + 1 - _MAX_CHATS)]:
                self._chats.pop(old).close()
            chat = Chat(
                session,
                registry,
                lambda: self._on_order(*key),
                on_hand_in=lambda: self.on_hand_in(*key),
                auditing=lambda: self.auditing(*key),
                note=_MODELLING_NOTE if modelling else "",
                modelling=modelling,
            )
            self._chats[key] = chat
            who = self._settings.recipient
            self._audit("chat_started", study=study_id, run=study.run_number, provider=who)
            return chat

    def end(self, study_id: str, run: int | None = None) -> None:
        """The conversation about one run; without a number, those about every run of the study."""
        with self._lock:
            keys = [k for k in self._chats if k[0] == study_id and run in (None, k[1])]
            ended = [self._chats.pop(key) for key in keys]
        for chat in ended:
            chat.close()

    def end_all(self) -> None:
        """After a change of the provider: a conversation never moves to another one."""
        for key in list(self._chats):
            self.end(*key)

    # -- texts that wait for a person ---------------------------------------------------------

    def waiting_texts(self, study_id: str, run: int | None = None) -> list[dict[str, Any]]:
        """What a language model wrote and nobody has approved. Fixed wording never waits."""
        study = self._store.get(study_id, run)
        if study.run is None:
            return []
        waiting = TextApprovals(self._store.workspace(*study.key)).waiting()
        return [
            {
                "approval_id": r["approval_id"],
                "text": r["text"],
                "what_to_do": own("text_approval", "waiting"),
            }
            for r in waiting
            if r["run"] == study.run and r["text"]["source"] == "model"
        ]

    def approve_text(self, study_id: str, run: int | None, approval_id: str) -> None:
        if approval_id not in {t["approval_id"] for t in self.waiting_texts(study_id, run)}:
            raise ChatRefused("unknown_approval")
        TextApprovals(self._store.workspace(study_id, run)).grant(approval_id)
        if chat := self.get(study_id, run):
            chat.text_approved(approval_id)
