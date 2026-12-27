"""Ready text for every code, in English and Spanish, so that the agent never writes its own.

Wording comes from the explain stage where it exists. The rest is in ``resources/phrases.json``
of this package, which awaits review.
"""

from __future__ import annotations

import json
from functools import cache
from importlib import resources
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from trasluz.core.gates import Outcome
from trasluz.explain import Facts
from trasluz.explain.facts import GateFact, StructureFact
from trasluz.explain.phrases import LANGUAGES, Language, phrase
from trasluz.explain.render import _MODALITY, expansions, fill

Text = dict[Language, str]
OTHER_MODALITY: Text = _MODALITY["other"]

#: Holds for every model, so it is a limit and not a warning.
_ALWAYS = "small_detail"
#: What the limits say about left and right.
SIDE_LIMITS = ("sides_unconfirmed", "sides_from_scanner_record")
#: The limits that show that the images did not come straight from a scanner.
FROM_A_FILE = ("sides_unconfirmed", "acquisition_not_stated")
#: Limits of a 3D model. They say nothing about a run that made none.
_OF_A_MODEL = (_ALWAYS, "thick_slices")


class Coded(BaseModel):
    """A code and the approved sentence that says it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    code: str
    text: Text


class Checks(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    outcomes: dict[str, Outcome] = Field(description="Check number to its worst outcome.")
    text: Text


@cache
def _load() -> dict[str, Any]:
    path = resources.files(__package__).joinpath("resources/phrases.json")
    return json.loads(path.read_text(encoding="utf-8"))


def own(*path: str, **values: object) -> Text:
    """A phrase of this package. A value is either the same in both languages or a ``Text``."""
    node = _load()
    for step in path:
        node = node[step]

    def value(v: object, language: Language) -> object:
        return v[language] if isinstance(v, dict) else v

    return {
        lang: node[lang].format(**{k: value(v, lang) for k, v in values.items()})
        for lang in LANGUAGES
    }


def has_own(*path: str) -> bool:
    node: Any = _load()
    for step in path:
        if step not in node:
            return False
        node = node[step]
    return True


def coded(section: str, code: str) -> Coded:
    return Coded(code=code, text=own(section, code))


def join(*texts: Text, separator: str = " ") -> Text:
    return {lang: separator.join(t[lang] for t in texts) for lang in LANGUAGES}


def sentence(text: Text) -> Text:
    """A clause of the explain stage as a sentence, by that stage's own filling code."""
    return {lang: fill("{{x}}.", {"x": text}, lang) for lang in LANGUAGES}


# -- facts of a report -------------------------------------------------------


def limits(facts: Facts, has_model: bool = True) -> list[Coded]:
    return [
        Coded(code=c, text=sentence(phrase("limit", c)))
        for c in facts.limits
        if has_model or c not in _OF_A_MODEL
    ]


def warnings(facts: Facts, has_model: bool = True) -> list[Coded]:
    """The limits that go with every result about this report, those about sides first."""
    found = [c for c in limits(facts, has_model) if c.code != _ALWAYS]
    return sorted(found, key=lambda c: c.code not in SIDE_LIMITS)


def not_assessed(facts: Facts) -> list[Coded]:
    return [Coded(code=c, text=phrase("not_assessed", c)) for c in facts.not_assessed]


def counts(facts: Facts) -> list[Coded]:
    wording = expansions(facts.model_copy(update={"structures": ()}), "clinician")
    ids = [q.id for q in facts.quantities if q.unit == "structures"]
    return [Coded(code=i.removeprefix("count_"), text=wording[f"n:{i}"]) for i in ids]


def _alone(facts: Facts, structure: StructureFact) -> dict[str, Text]:
    only = facts.model_copy(update={"structures": (structure,), "quantities": ()})
    return expansions(only, "patient")


def checks(gates: tuple[GateFact, ...], text: Text) -> Checks:
    return Checks(outcomes={str(g.gate): g.outcome for g in gates}, text=text)


def study_checks(facts: Facts) -> Checks:
    none = facts.model_copy(update={"structures": (), "quantities": ()})
    return checks(facts.study_gates, expansions(none, "clinician")["study_checks"])


def structure_checks(facts: Facts, s: StructureFact) -> Checks:
    return checks(s.gates, _alone(facts, s)[f"checks:{s.id}"])


def structure_name(facts: Facts, s: StructureFact) -> Text:
    """The plain name, with the side when the name does not already state it."""
    return _alone(facts, s)[f"name:{s.id}"]


def structure_reasons(facts: Facts, s: StructureFact) -> list[Coded]:
    """One sentence per reason. It says whether a check gave a warning or was not passed."""
    found = []
    for r in s.reasons:
        wording = _alone(facts, s.model_copy(update={"reasons": (r,)}))
        found.append(Coded(code=r.code, text=sentence(wording[f"reasons:{s.id}"])))
    return found


def tier(value: Any) -> Coded:
    return Coded(code=value.value, text=phrase("tier", value.value))


def state(value: Any) -> Coded:
    return Coded(code=value.value, text=phrase("state", value.value))


def measurements(facts: Facts) -> dict[str, Text]:
    """Quantity id to approved, rounded wording. Counts of structures are not measurements."""
    wording = expansions(facts, "clinician")
    return {q.id: wording[f"n:{q.id}"] for q in facts.quantities if q.unit != "structures"}


def modality(facts: Facts) -> Coded:
    """The kind of scan, in the words that list_series uses for the same study."""
    if facts.modality == "other" and "acquisition_not_stated" in facts.limits:
        return coded("modality", "not_stated")
    found = expansions(facts.model_copy(update={"structures": ()}), "clinician")["modality"]
    return Coded(code=facts.modality, text=found)


def draft_note() -> Text | None:
    """The line every text of fixed wording carries until that wording was reviewed."""
    return own("draft_note") if _load()["_reviewed"] is None else None


# -- fixed wording that does not hold for every study ------------------------


def fit[M: BaseModel](out: M, kind: str, has_model: bool, scan: Coded | None = None) -> M:
    """The result with the phrases replaced that do not hold for this kind of study or this run.

    The explain stage writes to the owner of the scan ("your scan") about a model. A test object
    has no owner, and a run that was stopped has no model. ``scan`` is the kind of scan, for a
    file that does not state it.
    """
    groups = _load()["fit"]
    names = ([] if has_model else ["no_model"]) + ([kind] if kind in groups else [])
    swaps = [
        (pair["from"][lang], pair["to"][lang])
        for name in names
        for pair in groups[name].values()
        for lang in LANGUAGES
    ]
    if scan is not None and scan.code == "not_stated":
        swaps += [(OTHER_MODALITY[lang], _inside(scan.text[lang])) for lang in LANGUAGES]
    if not swaps:
        return out

    def said(node: Any) -> Any:
        if isinstance(node, dict):
            return {k: said(v) for k, v in node.items()}
        if isinstance(node, list):
            return [said(v) for v in node]
        if isinstance(node, str):
            for old, new in swaps:
                node = node.replace(old, new)
        return node

    return type(out).model_validate_json(json.dumps(said(out.model_dump(mode="json"))))


def _inside(text: str) -> str:
    return text[:1].lower() + text[1:]


# -- studies -----------------------------------------------------------------


def kind_note(kind: str) -> Text | None:
    """What a reader must know when the study is not their own scan."""
    return own("kind_note", kind) if has_own("kind_note", kind) else None


def study_label(
    number: int, kind: str, alias: str | None, scan: tuple[str, int] | None = None
) -> Text:
    """A neutral name. ``scan`` is the kind of scan and the number of stacks, if known."""
    head = own("label", "study", n=number)
    if alias:
        head = {lang: f"{t} ({alias})" for lang, t in head.items()}
    parts = [own("label", kind)]
    if scan:
        modality, n = scan
        parts.append(own("modality", modality))
        parts.append(own("label", "one_stack") if n == 1 else own("label", "stacks", n=n))
    return join(head, join(*parts, separator=", "), separator=": ")
