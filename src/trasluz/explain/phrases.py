"""Approved wording and word lists, read from ``resources/``, and number formatting."""

from __future__ import annotations

import json
import math
import re
import unicodedata
from collections.abc import Iterable
from decimal import Decimal
from functools import cache
from importlib import resources
from typing import Any, Literal

Language = Literal["en", "es"]
Audience = Literal["patient", "clinician"]
LANGUAGES: tuple[Language, ...] = ("en", "es")
Bilingual = dict[Language, str]


@cache
def load(name: str) -> dict[str, Any]:
    text = resources.files(__package__).joinpath("resources", name).read_text(encoding="utf-8")
    return json.loads(text)


def phrase(*path: str) -> Bilingual:
    """An approved phrase in both languages, for example ``phrase("tier", "A")``."""
    node: Any = load("phrases.json")
    for step in path:
        node = node[step]
    return {"en": node["en"], "es": node["es"]}


def fold(text: str) -> str:
    """Lower-case without accents, for comparing words. Never used for display."""
    decomposed = unicodedata.normalize("NFD", text.casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


_WORD = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)*")


def words(text: str) -> list[str]:
    """Folded words of a text. A straight and a curly apostrophe count as the same."""
    return [w.replace("’", "'") for w in _WORD.findall(fold(text))]


@cache
def _list_pattern(terms: tuple[str, ...]) -> re.Pattern[str]:
    """One expression for a word list. '*' stays inside a word; a phrase spans whole words."""
    ordered = sorted((fold(t) for t in terms), key=len, reverse=True)
    body = "|".join(re.escape(t).replace(r"\*", "[^ ]*") for t in ordered)
    return re.compile(f"(?<= )(?:{body})(?= )")


def find_terms(terms: Iterable[str], tokens: list[str]) -> list[str]:
    """The words that match entries of a list ('word', 'word*', '*word' or a phrase)."""
    text = " " + " ".join(tokens) + " "
    return list(dict.fromkeys(_list_pattern(tuple(terms)).findall(text)))


def sides_in(tokens: list[str]) -> set[str]:
    """The sides ('left', 'right', 'relative') that a list of folded words states."""
    lists = load("side_terms.json")
    return {side for side in ("left", "right", "relative") if find_terms(lists[side], tokens)}


def anatomy_groups(tokens: list[str]) -> dict[int, str]:
    """Body parts named in a list of folded words: group number -> the matching words."""
    hits = enumerate(find_terms(g, tokens) for g in load("anatomy_terms.json")["groups"])
    return {number: found[0] for number, found in hits if found}


def format_number(value: float, language: Language) -> str:
    """Three significant figures from 10 up, two below. No thousands separator, because the
    English and Spanish conventions contradict each other. Spanish uses a decimal comma."""
    if not math.isfinite(value):
        raise ValueError("a quantity must be a finite number")
    if value == 0:
        return "0"
    figures = 3 if abs(value) >= 10 else 2
    exponent = math.floor(math.log10(abs(value)))
    rounded = round(Decimal(str(value)), figures - 1 - exponent)
    text = format(rounded, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text.replace(".", ",") if language == "es" else text
