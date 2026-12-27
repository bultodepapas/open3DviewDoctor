"""The one door to the tools: every call is budgeted, checked, approved, bounded and logged."""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError

from .context import Context, RenderedBy, Renderer, Runner, pipeline_runner
from .errors import ToolError
from .handlers import KNOWN_ERRORS, TOOLS, ToolSpec
from .policy import ApprovalRequest, Approver, Policy, deny
from .wording import coded
from .workspace import Session, Workspace, append_line, now

_CALLER = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._:/@-]{0,79}")
#: Arguments up to this size are logged as they are; larger ones as size and hash. The texts of
#: explain_submit are kept in full in private/explain-audit.jsonl.
_LOGGED_ARGUMENT_BYTES = 4_000
_LOCAL_PATH = re.compile(r"(?<![\w/])/(?:Users|home|root|srv|private|tmp|var|mnt|opt|Volumes)/")
_SPECS = {t.name: t for t in TOOLS}
#: What was decided about a call, to the code of the sentence that says who decided.
_APPROVED_BY = {"granted": "person", "standing": "standing"}


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _summary(result: dict[str, Any]) -> dict[str, Any]:
    """Scalars as they are and containers by size, for the log."""
    out: dict[str, Any] = {}
    for k, v in result.items():
        if isinstance(v, (dict, list)):
            out[k] = f"{len(v)} items"
        else:
            out[k] = v[:80] if isinstance(v, str) else v
    return out


def _problems(error: ValidationError) -> list[dict[str, str]]:
    return [
        {
            "field": ".".join(str(p) for p in e["loc"])[:120] or "(arguments)",
            "problem": e["msg"][:200],
        }
        for e in error.errors(include_input=False, include_url=False, include_context=False)[:10]
    ]


class Registry:
    """The tools of one session on one workspace.

    ``call`` never raises: it returns ``{"ok": true, "result": …}`` or
    ``{"ok": false, "error": {"code", "message", "text", "details"?}}``.
    """

    def __init__(
        self,
        workspace: Workspace,
        *,
        session: Session | None = None,
        caller: str = "unknown",
        policy: Policy | None = None,
        approver: Approver = deny,
        runner: Runner = pipeline_runner,
        renderer: Renderer | None = None,
        build_wait_s: float | None = None,
        rendered_by: RenderedBy | None = None,
        earlier_runs: tuple[Path, ...] = (),
    ):
        if not _CALLER.fullmatch(caller):
            raise ValueError("a caller label is up to 80 letters, digits, spaces and ._:/@-")
        self.workspace = workspace
        self.caller = caller
        self.policy = policy or workspace.config.policy
        self.approver = approver
        self.session = session or Session(f"mem-{secrets.token_hex(6)}")
        self.context = Context(
            workspace,
            self.session,
            self.policy,
            runner,
            renderer,
            build_wait_s,
            rendered_by=rendered_by or ("service" if renderer else "person"),
            earlier_runs=earlier_runs,
        )

    def specs(self) -> list[ToolSpec]:
        """The tools that exist here and that this policy allows, always in the same order."""
        return [t for t in TOOLS if self.policy.allows(t.name, t.level) and t.available()]

    def call(self, name: str, arguments: Any = None) -> dict[str, Any]:
        started = time.perf_counter()
        arguments = {} if arguments is None else arguments
        approval = "not_needed"
        try:
            spec, args = self._admit(name, arguments)
            approval, context = self._approve(spec, args)
            envelope = {"ok": True, "result": self._run(spec, args, context, approval)}
        except ToolError as error:
            if error.code == "approval_required":
                approval = "denied"
            envelope = {"ok": False, "error": error.payload()}
        try:
            self._log(name, arguments, approval, envelope, started)
        except OSError:
            return {"ok": False, "error": ToolError("audit_unavailable").payload()}
        return envelope

    def dispatch(self, name: str, arguments_json: str) -> str:
        """``call`` with JSON text on both sides, as the function-calling formats deliver it."""
        try:
            arguments = json.loads(arguments_json) if arguments_json.strip() else {}
        except (ValueError, RecursionError):
            arguments = arguments_json[:_LOGGED_ARGUMENT_BYTES]  # refused below, and logged
        return _dump(self.call(name, arguments))

    # -- the steps of a call --------------------------------------------------

    def _admit(self, name: str, arguments: Any) -> tuple[ToolSpec, BaseModel]:
        if not self.session.spend("calls", self.policy.max_calls):
            raise ToolError("budget_exhausted")
        spec = _SPECS.get(name) if isinstance(name, str) else None
        if spec is None or not spec.available():
            raise ToolError("unknown_tool", tools=[t.name for t in self.specs()])
        if not self.policy.allows(spec.name, spec.level):
            raise ToolError("not_permitted")
        if not isinstance(arguments, dict):
            problem = {"field": "(arguments)", "problem": "Input should be one JSON object"}
            raise ToolError("invalid_arguments", problems=[problem])
        text = _dump(arguments)
        if len(text.encode()) > spec.max_argument_bytes:
            raise ToolError("arguments_too_large", limit_bytes=spec.max_argument_bytes)
        try:
            return spec, spec.input.model_validate_json(text, strict=True)
        except ValidationError as error:
            raise ToolError("invalid_arguments", problems=_problems(error)) from None

    def _guarded(self, where: str, action: Any) -> Any:
        """Turn anything unexpected into a code. The details go to the operator's log."""
        try:
            return action()
        except ToolError:
            raise
        except Exception as error:  # noqa: BLE001 - no exception text may reach the agent
            self.workspace.log_error(where, error)
            code = next(
                (c for kind, c in KNOWN_ERRORS if isinstance(error, kind)), "internal_error"
            )
            raise ToolError(code) from None

    def _approve(self, spec: ToolSpec, args: BaseModel) -> tuple[str, Context]:
        """What was decided, and the context the handler gets."""
        check = spec.needs_approval
        if check is None:
            return "not_needed", self.context
        # Resolving the ids first means nobody is asked about a call that cannot succeed.
        subject = self._guarded(spec.name, lambda: self._subject(args))
        if not self._guarded(spec.name, lambda: check(self.context, args)):
            return "not_needed", self.context
        look = spec.earlier_stop
        stop = self._guarded(spec.name, lambda: look(self.context, args)) if look else None
        if stop is None and spec.name in self.policy.preapproved:
            return "standing", self.context
        arguments = args.model_dump(mode="json")
        # The arguments come from the validated model, so the order of the keys is fixed. The stop
        # is part of the id: a grant given before a stop, or for another one, does not count.
        parts = [self.session.name, spec.name, arguments, *([stop] if stop else [])]
        request = ApprovalRequest(
            approval_id=hashlib.sha256(_dump(parts).encode()).hexdigest()[:12],
            tool=spec.name,
            arguments=arguments,
            session=self.session.name,
            caller=self.caller,
            subject=subject,
            earlier_stop=stop,
        )
        # Only a plain True counts, so a callback that returns nothing or a message denies.
        granted = self._guarded(spec.name, lambda: self.approver(request)) is True
        if stop is not None:
            # Not an error: the handler answers with the earlier result unless a person said yes.
            context = replace(self.context, past_stop=granted, approval_id=request.approval_id)
            return "granted" if granted else "denied", context
        if not granted:
            raise ToolError("approval_required", approval_id=request.approval_id)
        return "granted", self.context

    def _subject(self, args: BaseModel) -> str:
        """The study a call is about, for the person who approves. Never shown to the agent."""
        if hasattr(args, "study_id"):
            key = self.session.resolve("st", args.study_id)
        else:
            if hasattr(args, "workspace_id"):
                run_key = self.session.resolve("mw", args.workspace_id).split("/")[0]
            else:
                run_key = self.session.resolve("rp", args.report_id)
            run = self.workspace.run(run_key)
            if run is None:
                raise ToolError("unknown_id")
            key = run.study
        return self.workspace.study(key).source

    def _run(
        self, spec: ToolSpec, args: BaseModel, context: Context, approval: str
    ) -> dict[str, Any]:
        def action() -> dict[str, Any]:
            out = spec.handler(context, args)
            if approval in _APPROVED_BY and "approved_by" in type(out).model_fields:
                out.approved_by = coded("approved_by", _APPROVED_BY[approval])
            # Without the empty fields: a bare null says nothing and invites a guess.
            text = out.model_dump_json(exclude_none=True)
            if len(text.encode()) > spec.max_result_bytes:
                raise ToolError("result_too_large", limit_bytes=spec.max_result_bytes)
            spec.output.model_validate_json(text)
            if _LOCAL_PATH.search(text) or any(p in text for p in self._private):
                self.workspace.log_error(spec.name, ValueError("a local path was in the result"))
                raise ToolError("result_blocked")
            return json.loads(text)

        return self._guarded(spec.name, action)

    @property
    def _private(self) -> list[str]:
        # As they would look inside JSON text.
        return [json.dumps(p, ensure_ascii=False)[1:-1] for p in self.workspace.private_strings()]

    def _log(
        self, name: Any, arguments: Any, approval: str, envelope: dict[str, Any], started: float
    ) -> None:
        text = _dump(arguments)
        if len(text.encode()) > _LOGGED_ARGUMENT_BYTES:
            digest = hashlib.sha256(text.encode()).hexdigest()
            arguments = {"omitted_bytes": len(text.encode()), "sha256": digest}
        body = _dump(envelope)
        spec = _SPECS.get(name) if isinstance(name, str) else None
        append_line(
            self.workspace.audit_path,
            {
                "time": now(),
                "session": self.session.name,
                "caller": self.caller,
                "tool": str(name)[:80],
                "arguments": arguments,
                "data_level": spec.level if spec else None,
                "approval": approval,
                "ok": envelope["ok"],
                "result": _summary(envelope["result"])
                if envelope["ok"]
                else {k: v for k, v in envelope["error"].items() if k != "text"},
                "result_bytes": len(body.encode()),
                "result_sha256": hashlib.sha256(body.encode()).hexdigest(),
                "ms": round((time.perf_counter() - started) * 1000),
            },
        )
