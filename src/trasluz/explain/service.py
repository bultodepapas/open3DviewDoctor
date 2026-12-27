"""What the pipeline calls: a report goes in, checked text comes out, always."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from trasluz.core.report import FidelityReport

from .audit import log_request, log_response
from .checker import Verdict, Violation, check
from .exchange import REQUEST_FILE, ExchangePending, FileExchangeProvider
from .facts import build_facts, structure_ids, unmapped_phrases
from .phrases import LANGUAGES, Audience, Language, phrase
from .provider import (
    ExplainRequest,
    ExplainResponse,
    Provider,
    ResponseInvalid,
    build_request,
)
from .render import expansions, fill
from .templates import TemplateProvider

AUDIT_FILE = "explain-audit.jsonl"


class ExplanationSegment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    section: str
    structure_key: str | None = Field(default=None, description="Key in the fidelity report.")
    text: dict[Language, str]


class Explanation(BaseModel):
    """The text to show, with where it came from."""

    model_config = ConfigDict(extra="forbid")

    audience: Audience
    languages: tuple[Language, ...]
    segments: list[ExplanationSegment]
    ai_generated: bool
    ai_label: dict[Language, str] | None = Field(description="Show it whenever it is set.")
    approval_required: bool = Field(
        description="A person approves text written by a model, and any text shown to a patient."
    )
    provider: str = Field(description="Who wrote the text shown.")
    model: str
    prompt_version: str
    request_id: str
    fallback: bool = Field(description="The provider's text was rejected; this is the template's.")
    rejected_provider: str | None = None
    violations: tuple[Violation, ...] = Field(
        default=(), description="Why the provider's text was rejected."
    )
    unmapped: list[str] = Field(
        default_factory=list,
        description="Report entries without approved wording. For the operator, not for display.",
    )

    def text(self, section: str, language: Language, structure_key: str | None = None) -> str:
        for s in self.segments:
            if s.section == section and s.structure_key == structure_key:
                return s.text[language]
        raise KeyError((section, structure_key))

    def save(self, path: str | Path) -> None:
        Path(path).write_text(self.model_dump_json(indent=2) + "\n", encoding="utf-8")


def _explanation(
    report: FidelityReport,
    request: ExplainRequest,
    response: ExplainResponse,
    provider: Provider,
    rejected: tuple[str, Verdict] | None,
) -> Explanation:
    keys = structure_ids(report)
    wording = expansions(request.facts, request.audience)
    by_language = {(s.section, s.structure_id): s.text for s in response.segments}
    segments = [
        ExplanationSegment(
            section=spec.section,
            structure_key=keys[spec.structure_id] if spec.structure_id else None,
            text={
                lang: fill(by_language[spec.section, spec.structure_id][lang].strip(), wording, lang)
                for lang in request.languages
            },
        )
        for spec in request.segments
    ]
    label = phrase("ai_label")
    ai = provider.external
    return Explanation(
        audience=request.audience,
        languages=request.languages,
        segments=segments,
        ai_generated=ai,
        ai_label={lang: label[lang] for lang in request.languages} if ai else None,
        approval_required=ai or request.audience == "patient",
        provider=provider.name,
        model=response.model,
        prompt_version=request.prompt_version,
        request_id=request.request_id,
        fallback=rejected is not None,
        rejected_provider=rejected[0] if rejected else None,
        violations=rejected[1].violations if rejected else (),
        unmapped=unmapped_phrases(report),
    )


def _ask(
    provider: Provider, request: ExplainRequest
) -> tuple[ExplainResponse | None, Any, Verdict]:
    """The provider's answer, what to log of it, and the verdict. A provider that fails in
    any way is a rejection, so the pipeline always finishes."""
    try:
        response = provider.complete(request)
        return response, response.model_dump(mode="json"), check(response, request)
    except ExchangePending:
        raise
    except ResponseInvalid as e:
        return None, e.raw, Verdict.of([Violation(rule="schema", detail=str(e))])
    except Exception as e:  # noqa: BLE001 - see the docstring
        detail = f"{type(e).__name__}: {e}"
        return None, None, Verdict.of([Violation(rule="provider_error", detail=detail)])


def _run(
    report: FidelityReport,
    request: ExplainRequest,
    provider: Provider,
    audit_log: Path | None,
    *,
    request_logged: bool = False,
) -> Explanation:
    def ask(who: Provider, logged: bool) -> tuple[ExplainResponse | None, Verdict]:
        if audit_log is not None and not logged:
            log_request(audit_log, request, who.name, who.external)
        response, raw, verdict = _ask(who, request)
        if audit_log is not None:
            log_response(
                audit_log, request, who.name, who.external,
                model=response.model if response else None, response=raw, verdict=verdict,
            )
        return response, verdict

    response, verdict = ask(provider, request_logged)
    if response is not None and verdict.accepted:
        return _explanation(report, request, response, provider, None)
    templates = TemplateProvider()
    fallback, own = ask(templates, False)
    if fallback is None or not own.accepted:
        # A defect in this package, never a reason to show unchecked text.
        raise RuntimeError(f"the template text failed the checker: {own.violations}")
    return _explanation(report, request, fallback, templates, (provider.name, verdict))


def explain(
    report: FidelityReport,
    *,
    provider: Provider | None = None,
    languages: tuple[Language, ...] = LANGUAGES,
    audience: Audience = "patient",
    audit_log: str | Path | None = None,
) -> Explanation:
    """Text for a report. Without a provider it comes from the templates.

    A provider that runs elsewhere needs ``audit_log``: nothing leaves unrecorded.
    Text that fails the checker is replaced by the templates' and the reasons are kept.
    """
    provider = provider or TemplateProvider()
    if provider.external and audit_log is None:
        raise ValueError("an external provider needs audit_log: it records what left the server")
    request = build_request(build_facts(report), languages=languages, audience=audience)
    return _run(report, request, provider, Path(audit_log) if audit_log else None)


def _audit_path(report_path: Path, audit_log: str | Path | None) -> Path:
    # Beside the report, not in the exchange directory: whoever plays the provider can
    # write there.
    return Path(audit_log) if audit_log else report_path.parent / AUDIT_FILE


def prepare_exchange(
    report_path: str | Path,
    exchange_dir: str | Path,
    *,
    languages: tuple[Language, ...] = LANGUAGES,
    audience: Audience = "patient",
    audit_log: str | Path | None = None,
) -> Path:
    """Write the request for a report into ``exchange_dir``. Returns the request file."""
    report_path = Path(report_path)
    request = build_request(
        build_facts(FidelityReport.load(report_path)), languages=languages, audience=audience
    )
    path = FileExchangeProvider.prepare(request, exchange_dir)
    log_request(
        _audit_path(report_path, audit_log), request, FileExchangeProvider.name,
        FileExchangeProvider.external,
    )
    return path


def finish_exchange(
    report_path: str | Path,
    exchange_dir: str | Path,
    *,
    audit_log: str | Path | None = None,
) -> Explanation:
    """Check the answer in ``exchange_dir`` against the report and return the text.

    Only the audience and the languages are taken from the request file. The facts are
    rebuilt from the report, so an edited request file changes nothing.
    """
    report_path = Path(report_path)
    report = FidelityReport.load(report_path)
    stored = json.loads((Path(exchange_dir) / REQUEST_FILE).read_text(encoding="utf-8"))
    request = build_request(
        build_facts(report), languages=tuple(stored["languages"]), audience=stored["audience"]
    )
    return _run(
        report, request, FileExchangeProvider(exchange_dir), _audit_path(report_path, audit_log),
        request_logged=True,
    )
