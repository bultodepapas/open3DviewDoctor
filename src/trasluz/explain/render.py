"""Placeholders: what each one expands to, which text needs which, and filling them in.

Every number, name, side, tier, state, reason and fixed statement reaches the reader
through a placeholder. The expansions describe themselves ("a model volume of about
12 cm³"), so a text cannot attach the wrong meaning to a value.
"""

from __future__ import annotations

import re

from pydantic import BaseModel, ConfigDict

from trasluz.core.gates import Outcome
from trasluz.core.structures import State

from .facts import Facts, GateFact, Quantity, ReasonFact, StructureFact
from .phrases import (
    LANGUAGES,
    Audience,
    Bilingual,
    Language,
    format_number,
    phrase,
    sides_in,
    words,
)

PLACEHOLDER = re.compile(r"\{\{([a-z_]+(?::[a-z0-9_]+)?)\}\}")
SECTIONS = ("summary", "acquisition", "structure", "not_assessed", "notice")

# Characters of free prose allowed on top of what the placeholders expand to.
_PROSE_ALLOWANCE = {
    ("summary", "patient"): 350,
    ("summary", "clinician"): 350,
    ("acquisition", "patient"): 200,
    ("acquisition", "clinician"): 250,
    ("structure", "patient"): 160,
    ("structure", "clinician"): 220,
}

_MODALITY: dict[str, Bilingual] = {
    "CT": {"en": "CT", "es": "TC"},
    "CBCT": {"en": "cone-beam CT", "es": "TC de haz cónico"},
    "MR": {"en": "MRI", "es": "RM"},
    "other": {"en": "other modality", "es": "otra modalidad"},
}


class SegmentSpec(BaseModel):
    """One text to write: which placeholders it must and may use, and how long it may be."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    section: str
    structure_id: str | None = None
    required: tuple[str, ...]
    optional: tuple[str, ...] = ()
    verbatim: bool = False
    max_chars: int


def token(name: str) -> str:
    return "{{" + name + "}}"


def _join(parts: list[Bilingual], separator: str = "; ") -> Bilingual:
    return {lang: separator.join(p[lang] for p in parts) for lang in LANGUAGES}


def _name(s: StructureFact, audience: Audience) -> Bilingual:
    """The structure's name. The side is added when the name does not already state it."""
    names: Bilingual = {
        "en": s.clinical_name if audience == "clinician" else s.name_en,
        "es": s.name_es,
    }
    if s.side is None:
        return names
    side = phrase("side", s.side)
    return {
        lang: name if s.side in sides_in(words(name)) else f"{name} ({side[lang]})"
        for lang, name in names.items()
    }


def _reason(r: ReasonFact) -> Bilingual:
    if r.outcome is None:
        return phrase("reason_clause", r.code)
    return _join([phrase("reason_subject", r.code), phrase("reason_verb", r.outcome)], " ")


def _gates(gates: tuple[GateFact, ...]) -> Bilingual:
    if not gates:
        return phrase("no_checks")
    parts = []
    for g in gates:
        part = _join([phrase("gate", str(g.gate)), phrase("outcome", g.outcome.value)], ": ")
        parts.append(_join([part, phrase("incomplete")], " ") if g.incomplete else part)
    return _join(parts)


def _count(q: Quantity) -> Bilingual:
    n = int(q.values[0])
    if q.kind == "count_all":
        return {
            "en": f"{n} structure" if n == 1 else f"{n} structures",
            "es": f"{n} estructura" if n == 1 else f"{n} estructuras",
        }
    label = phrase("state", q.kind.removeprefix("count_"))
    return {
        "en": f"{n} marked “{label['en']}”",
        "es": f"{n} con la indicación «{label['es']}»",
    }


def _quantity(q: Quantity) -> Bilingual:
    if q.unit == "structures":
        return _count(q)
    en, es = (" × ".join(format_number(v, lang) for v in q.values) for lang in LANGUAGES)
    match q.kind:
        case "volume":
            part_en = " (only the part inside the scan)" if q.partial else ""
            part_es = " (solo la parte dentro del estudio)" if q.partial else ""
            return {
                "en": f"a model volume of about {en} cm³ by voxel count{part_en}",
                "es": f"un volumen aproximado del modelo de {es} cm³ por conteo de vóxeles{part_es}",
            }
        case "volume_change":
            return {
                "en": f"a volume change of {en} % from outline to 3D surface",
                "es": f"un cambio de volumen de {es} % entre el contorno y la superficie 3D",
            }
        case "deviation_p95":
            return {
                "en": f"a 95th-percentile surface deviation of {en} mm",
                "es": f"una desviación de la superficie de {es} mm en el percentil 95",
            }
        case "deviation_max":
            return {
                "en": f"a maximum surface deviation of {en} mm",
                "es": f"una desviación máxima de la superficie de {es} mm",
            }
        case "voxel_size":
            return {
                "en": f"a voxel size of {en} mm",
                "es": f"un tamaño de vóxel de {es} mm",
            }
        case "slice_spacing":
            return {
                "en": f"a slice spacing of {en} mm",
                "es": f"una separación entre cortes de {es} mm",
            }
    raise ValueError(f"no wording for a quantity of kind {q.kind}")


def _not_assessed(facts: Facts, audience: Audience) -> Bilingual:
    items = _join([phrase("not_assessed", code) for code in facts.not_assessed])
    lead, close = phrase("not_assessed_lead"), phrase("not_assessed_close")
    priority = phrase("priority", audience)
    return {
        lang: f"{lead[lang]}: {items[lang]}. {close[lang]} {priority[lang]}" for lang in LANGUAGES
    }


def expansions(facts: Facts, audience: Audience) -> dict[str, Bilingual]:
    """Every placeholder this audience's texts may use, with its wording in both languages."""
    out: dict[str, Bilingual] = {
        "modality": _MODALITY[facts.modality],
        "limits": _join([phrase("limit", code) for code in facts.limits]),
        "study_checks": _join([_gates(facts.study_gates), phrase("study_checks_scope")], " "),
        "review": phrase("review", str(facts.overlay_reviewed).lower()),
        "not_assessed": _not_assessed(facts, audience),
        "notice": {"en": facts.notice_en, "es": facts.notice_es},
    }
    for s in facts.structures:
        out[f"name:{s.id}"] = _name(s, audience)
        out[f"tier:{s.id}"] = phrase("tier", s.tier.value)
        out[f"state:{s.id}"] = phrase("state", s.state.value)
        out[f"checks:{s.id}"] = _gates(s.gates)
        if s.reasons:
            out[f"reasons:{s.id}"] = _join([_reason(r) for r in s.reasons])
    for q in facts.quantities:
        out[f"n:{q.id}"] = _quantity(q)
    return out


def _structure_spec(
    facts: Facts, s: StructureFact, audience: Audience
) -> tuple[list[str], list[str]]:
    required, optional = [f"name:{s.id}", f"state:{s.id}"], []
    # "Measured from your scan" next to "not shown" would invite trust in a rejected shape.
    if s.state is not State.NOT_RELIABLE:
        required.append(f"tier:{s.id}")
    elif audience == "clinician":
        optional.append(f"tier:{s.id}")
    if s.reasons:
        required.append(f"reasons:{s.id}")
    if audience == "clinician":
        required.append(f"checks:{s.id}")
    optional += [f"n:{q.id}" for q in facts.quantities if q.structure_id == s.id]
    return required, optional


def segment_specs(facts: Facts, audience: Audience) -> tuple[SegmentSpec, ...]:
    """The texts an explanation consists of, in reading order."""
    wording = expansions(facts, audience)

    def spec(section: str, required: list[str], optional: list[str], sid: str | None = None):
        length = max(sum(len(wording[p][lang]) for p in required + optional) for lang in LANGUAGES)
        verbatim = section in ("not_assessed", "notice")
        extra = 0 if verbatim else _PROSE_ALLOWANCE[section, audience]
        return SegmentSpec(
            section=section, structure_id=sid, required=tuple(required),
            optional=tuple(optional), verbatim=verbatim, max_chars=length + extra,
        )

    counts = [f"n:{q.id}" for q in facts.quantities if q.unit == "structures"]
    acquisition, acquisition_optional = ["limits"], ["modality"]
    if audience == "clinician":
        sizes = [f"n:{q.id}" for q in facts.quantities if q.id in ("voxel_size", "slice_spacing")]
        acquisition, acquisition_optional = ["modality", "limits", "study_checks"], sizes
    elif any(g.outcome in (Outcome.WARN, Outcome.FAIL) for g in facts.study_gates):
        acquisition.append("study_checks")
    return (
        # No names here: next to the counts, a text could give a structure a state it lacks.
        spec("summary", [*counts, "review"], []),
        spec("acquisition", acquisition, acquisition_optional),
        *(spec("structure", *_structure_spec(facts, s, audience), s.id) for s in facts.structures),
        spec("not_assessed", ["not_assessed"], []),
        spec("notice", ["notice"], []),
    )


_OPENERS = "\"'“‘«(¿¡ "
#: "es concuerda con las imágenes" is no sentence, so a state after this word is quoted.
_IS = re.compile(r"\b(?:is|es) $")
_QUOTED: Bilingual = {"en": "“{}”", "es": "«{}»"}


def fill(text: str, wording: dict[str, Bilingual], language: Language) -> str:
    """Replace the placeholders in one pass; an expansion is never scanned again.

    An expansion that starts a sentence gets a capital. A tier or state label inside a
    sentence loses its capital unless it is quoted. A state after "is" gets quotation marks
    if the writer left them out.
    """
    out = ""
    position = 0
    for match in PLACEHOLDER.finditer(text):
        out += text[position : match.start()]
        value = wording[match.group(1)][language]
        before = out.rstrip(_OPENERS)
        if not before or before[-1] in ".!?":
            value = value[:1].upper() + value[1:]
        elif match.group(1).startswith("state:") and _IS.search(out):
            value = _QUOTED[language].format(value)
        elif match.group(1).startswith(("tier:", "state:")) and out[-1:] not in "\"“«":
            value = value[:1].lower() + value[1:]
        out += value
        position = match.end()
    return out + text[position:]
