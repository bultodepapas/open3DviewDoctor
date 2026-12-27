"""The default writer: fixed sentences in English and Spanish, no language model."""

from __future__ import annotations

from trasluz.core.structures import State

from .phrases import Audience, Bilingual
from .provider import ExplainRequest, ExplainResponse, ResponseSegment
from .render import SegmentSpec, token

TEMPLATE_VERSION = "templates-1"

_REASON_LEAD: dict[State, Bilingual] = {
    State.CONSISTENT: {"en": ". Note: ", "es": ". Nota: "},
    State.CARE: {"en": ": ", "es": ": "},
    State.NOT_RELIABLE: {"en": ". Reason: ", "es": ". Motivo: "},
}


def _list(names: list[str], last: str) -> str:
    tokens = [token(n) for n in names]
    if len(tokens) < 2:
        return "".join(tokens)
    return f"{', '.join(tokens[:-1])} {last} {tokens[-1]}"


def _summary(spec: SegmentSpec, audience: Audience) -> Bilingual:
    total, *states = [p for p in spec.required if p.startswith("n:")]
    detail_en = f": {_list(states, 'and')}" if states else ""
    detail_es = f": {_list(states, 'y')}" if states else ""
    if audience == "patient":
        en = "This 3D model was built by computer from the images of your scan."
        es = "Este modelo 3D se creó de forma automática a partir de las imágenes de su estudio."
    else:
        en = "3D model for discussion, teaching and research, built automatically from the scan."
        es = "Modelo 3D para conversación, docencia e investigación, creado de forma automática."
    return {
        "en": f"{en} It covers {token(total)}{detail_en}. {token('review')}.",
        "es": f"{es} Incluye {token(total)}{detail_es}. {token('review')}.",
    }


def _acquisition(spec: SegmentSpec, audience: Audience) -> Bilingual:
    if audience == "patient":
        en = f"What limits the detail: {token('limits')}."
        es = f"Qué limita el detalle: {token('limits')}."
    else:
        sizes = list(spec.optional)
        en = f"Acquisition: {token('modality')}"
        es = f"Adquisición: {token('modality')}"
        if sizes:
            en += f", with {_list(sizes, 'and')}"
            es += f", con {_list(sizes, 'y')}"
        en += f". Limits: {token('limits')}."
        es += f". Límites: {token('limits')}."
    if "study_checks" in spec.required:
        en += f" Checks on the scan as a unit: {token('study_checks')}."
        es += f" Comprobaciones del estudio en conjunto: {token('study_checks')}."
    return {"en": en, "es": es}


def _structure(spec: SegmentSpec, state: State) -> Bilingual:
    sid = spec.structure_id
    lead = f"{token(f'name:{sid}')}: "
    if f"tier:{sid}" in spec.required:
        lead += f"{token(f'tier:{sid}')}. "
    lead += token(f"state:{sid}")
    en = es = lead
    if f"reasons:{sid}" in spec.required:
        reasons = token(f"reasons:{sid}")
        en += f"{_REASON_LEAD[state]['en']}{reasons}"
        es += f"{_REASON_LEAD[state]['es']}{reasons}"
    en, es = en + ".", es + "."
    if f"checks:{sid}" in spec.required:
        en += f" Checks: {token(f'checks:{sid}')}."
        es += f" Comprobaciones: {token(f'checks:{sid}')}."
    numbers = [p for p in spec.optional if p.startswith("n:")]
    if numbers:
        en += f" Model figures: {_list(numbers, 'and')}."
        es += f" Cifras del modelo: {_list(numbers, 'y')}."
    return {"en": en, "es": es}


class TemplateProvider:
    """Deterministic text from the facts. Nothing leaves the process."""

    name = "templates"
    external = False

    def complete(self, request: ExplainRequest) -> ExplainResponse:
        segments = []
        for spec in request.segments:
            if spec.verbatim:
                text = {"en": token(spec.required[0]), "es": token(spec.required[0])}
            elif spec.section == "summary":
                text = _summary(spec, request.audience)
            elif spec.section == "acquisition":
                text = _acquisition(spec, request.audience)
            else:
                state = request.facts.structure(spec.structure_id).state
                text = _structure(spec, state)
            segments.append(
                ResponseSegment(
                    section=spec.section,
                    structure_id=spec.structure_id,
                    text={lang: text[lang] for lang in request.languages},
                )
            )
        return ExplainResponse(
            request_id=request.request_id, model=TEMPLATE_VERSION, segments=segments
        )
