"""The exchange with whoever writes the text: one request shape, one response shape.

A real provider adapter sends ``request.system`` as the system prompt and
``request.user_payload()`` as the user message, and parses the reply with
``parse_response``. The file exchange does the same through files.
"""

from __future__ import annotations

import hashlib
import json
import re
from functools import cache
from importlib import resources
from typing import Any, Literal, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .facts import Facts
from .phrases import LANGUAGES, Audience, Bilingual, Language, load
from .render import SegmentSpec, expansions, segment_specs

MAX_RESPONSE_CHARS = 1_000_000


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ResponseSegment(_Model):
    section: Literal["summary", "acquisition", "structure", "not_assessed", "notice"]
    structure_id: str | None = Field(
        default=None, description="Set for section 'structure', null for the others."
    )
    text: dict[Language, str] = Field(description="One text per requested language.")


class ExplainResponse(_Model):
    request_id: str = Field(description="Copied from the request.")
    model: str = Field(
        pattern=r"^[A-Za-z0-9][A-Za-z0-9 ._:/@+\-\[\]()]{0,119}$",
        description="Exact name of the model that wrote the text.",
    )
    segments: list[ResponseSegment] = Field(max_length=1000)


class ExplainRequest(_Model):
    request_id: str = Field(description="Hash of the rest of the request.")
    prompt_version: str
    system: str
    audience: Audience
    languages: tuple[Language, ...]
    facts: Facts
    segments: tuple[SegmentSpec, ...]
    placeholders: dict[str, dict[Language, str]]
    allowed_words: dict[Language, list[str]]
    output_schema: dict[str, Any]

    def user_payload(self) -> str:
        """Everything but the system prompt, as the JSON text of the user message."""
        return self.model_dump_json(exclude={"system"}, indent=1)


class ResponseInvalid(ValueError):
    """The reply is not a valid :class:`ExplainResponse`. ``raw`` is what was received."""

    def __init__(self, message: str, raw: str):
        self.raw = raw
        super().__init__(message)


@runtime_checkable
class Provider(Protocol):
    """Writes the text. ``external`` means the request leaves this process, so it is logged
    before the call and the result counts as written by a model."""

    name: str
    external: bool

    def complete(self, request: ExplainRequest) -> ExplainResponse: ...


def _sentence_list() -> str:
    """The reviewed sentences, from the file the checker reads, so the two cannot differ."""
    lines = ["Reviewed sentences, by section and language:"]
    for section, by_language in load("sentences.json").items():
        if section.startswith("_"):
            continue
        for language in LANGUAGES:
            lines += ["", f"{section}, {language}:", *(f"- {s}" for s in by_language[language])]
    return "\n".join(lines)


@cache
def system_prompt() -> tuple[str, str]:
    """The prompt and its version. The version carries a hash, so an edit always shows."""
    text = resources.files(__package__).joinpath("PROVIDER_PROMPT.md").read_text(encoding="utf-8")
    match = re.match(r"Prompt version: (\S+)\n", text)
    if match is None:
        raise RuntimeError("PROVIDER_PROMPT.md must start with 'Prompt version: <name>'")
    text = f"{text.strip()}\n\n{_sentence_list()}"
    digest = hashlib.sha256(text.encode()).hexdigest()[:8]
    return text[match.end() :].strip(), f"{match.group(1)}+{digest}"


def build_request(
    facts: Facts, *, languages: tuple[Language, ...] = LANGUAGES, audience: Audience = "patient"
) -> ExplainRequest:
    """The complete request. The same facts always give the same request and the same id."""
    languages = tuple(dict.fromkeys(languages))
    if not languages or any(lang not in LANGUAGES for lang in languages):
        raise ValueError(f"languages must be chosen from {LANGUAGES}")
    if audience not in ("patient", "clinician"):
        raise ValueError("audience must be 'patient' or 'clinician'")
    facts = facts.for_audience(audience)
    system, version = system_prompt()
    specs = segment_specs(facts, audience)
    usable = {p for s in specs for p in (*s.required, *s.optional)}
    wording: dict[str, Bilingual] = expansions(facts, audience)
    draft = ExplainRequest(
        request_id="",
        prompt_version=version,
        system=system,
        audience=audience,
        languages=languages,
        facts=facts,
        segments=specs,
        placeholders={
            name: {lang: text[lang] for lang in languages}
            for name, text in wording.items()
            if name in usable
        },
        allowed_words={lang: load("allowed_words.json")[lang] for lang in languages},
        output_schema=ExplainResponse.model_json_schema(),
    )
    digest = hashlib.sha256(draft.model_dump_json().encode()).hexdigest()
    return draft.model_copy(update={"request_id": digest[:16]})


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("a key appears twice in one object")
    return result


def parse_response(raw: str) -> ExplainResponse:
    """Parse a reply. Raises :class:`ResponseInvalid`; never repairs or guesses."""
    if len(raw) > MAX_RESPONSE_CHARS:
        raise ResponseInvalid("the reply is too long", raw[:10_000])
    try:
        return ExplainResponse.model_validate(json.loads(raw, object_pairs_hook=_no_duplicate_keys))
    except ValidationError as e:
        first = e.errors()[0]
        where = ".".join(str(p) for p in first["loc"])
        message = f"{e.error_count()} schema error(s), first at '{where}': {first['msg']}"
        raise ResponseInvalid(message, raw) from e
    except (ValueError, RecursionError) as e:
        raise ResponseInvalid(f"not valid JSON: {e}", raw) from e
