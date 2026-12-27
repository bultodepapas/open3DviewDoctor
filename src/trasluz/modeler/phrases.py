"""Ready text in English and Spanish for every code this stage writes. Awaiting review."""

from __future__ import annotations

import json
from functools import cache
from importlib import resources

Text = dict[str, str]


@cache
def _load() -> dict[str, dict[str, Text]]:
    path = resources.files(__package__).joinpath("resources/phrases.json")
    return json.loads(path.read_text(encoding="utf-8"))


def say(section: str, code: str) -> Text:
    """``KeyError`` for a code without a sentence: a code must never stand alone."""
    return dict(_load()[section][code])


def decision(code: str, reasons: list[str], people: int | None = None) -> Text:
    """The sentence for a decision. It names the scripts only where they made it. For an inferred
    part it says what the part rests on; ``people``: how many are in the reference shape."""
    if code == "rejected" and any(r.startswith("auditor_") for r in reasons):
        return say("left_out", "by_the_auditor")
    basis = next((r for r in reasons if r in codes("inferred")), None)
    if code != "inferred" or basis is None:
        return say("decision", code)
    of = {"en": f"{people} people" if people else "other people",
          "es": f"{people} personas" if people else "otras personas"}  # fmt: skip
    return {lang: t.replace("{people}", of[lang]) for lang, t in say("inferred", basis).items()}


def codes(section: str) -> list[str]:
    return list(_load()[section])
