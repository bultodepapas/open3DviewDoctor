"""What the names in the tools' results, and the person's own words, let the model say of a body part.

- **A name** that a tool gave may be said without its remark in brackets, and one word of it may stand
  alone: "the disc between L4 and L5", "that disc". So may a level of the spine that is in a name.
- **A word that only the person used** gives no fact. It may name what the scan was made of, or what
  the software cannot label. "The model shows the knee" stays a statement that no tool made.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from typing import Any

from trasluz.explain.phrases import find_terms, load, sides_in

from .modelling_check import NO, TURNS, Piece, Words, names_in, one, sentences_of

_LEVEL = re.compile(r"[clts]\d{1,2}")
_VERTEBRA = ["vertebr*", "hueso*", "bone*"]
_DISC = ["disc", "discs", "disk", "disks", "disco", "discos"]
#: A general word, and the words of a name that it is true of: the aorta is a vessel.
_GENERAL = (
    (["vessel", "vessels", "vaso", "vasos"], ["aort*", "arter*", "vein*", "vena*", "cava"]),
    (["pelvis", "pelvic"], ["pelvi*", "iliac*"]),
    (["spine", "columna"], ["vertebr*"]),
)
_OWNERS = frozenset(
    ("the", "a", "an", "your", "my", "la", "el", "las", "los", "una", "un", "su", "sus", "mi")
)
_OF = frozenset(("of", "de", "del"))
#: What was made of the person's body part. A picture or a model is made here: only a call may say so.
_SCANS = [
    *("ct", "tc", "tac", "mr", "mri", "rm", "ray", "rays", "radiografia*", "scan", "scans"),
    *("exploracion*", "estudio", "study", "images", "imagenes"),
]
_MADE_HERE = ["model", "modelo", "picture*", "image", "imagen", "view", "views", "vista", "vistas"]
_NAMING = [
    *("identif*", "label*", "etiquet*", "name", "names", "nombr*", "recogni*", "reconoc*"),
    *("show", "mostrar*", "muestra*", "find", "encontrar", "draw", "dibuj*"),
]
_NEW_CLAUSE = frozenset(
    {
        *("que", "that", "which", "who", "whose", "donde", "where", "porque", "because", "si"),
        *("but", "pero", "sino", "although", "aunque", "whether", "if", "cual"),
    }
)
_GOES_ON = frozenset(("y", "e", "o", "u", "ni", "and", "or", "nor", "todavia", "aun", "yet"))
_WISHES = [
    *("add", "draw", "label", "model", "show", "build", "separate"),
    *("anadir", "dibujar", "etiquetar", "modelar", "mostrar", "construir", "separar"),
]
_VERBS = frozenset(("is", "are", "was", "were", "has", "have", "es", "esta", "estan", "tiene"))


def _is(word: str, terms: list[str]) -> bool:
    return bool(find_terms(terms, [word]))


class Named:
    """The names of structures that the tools gave, and the words that the person used."""

    def __init__(self) -> None:
        self.names: set[Words] = set()
        self.levels: set[str] = set()
        self._pairs: set[Words] = set()
        self._words: set[str] = set()
        self._raw: set[str] = set()
        self._asked: set[str] = set()

    def add_person(self, words: Words) -> None:
        self._asked |= {one(w) for w in words}

    def add(self, answer: Any, split: Callable[[str], Words]) -> Iterator[tuple[set[Words], Any]]:
        """Takes the names in. Gives each of them back with the entry that it stands in."""
        if isinstance(answer, list):
            for x in answer:
                yield from self.add(x, split)
        elif isinstance(answer, dict):
            name = answer.get("name")
            if isinstance(name, dict):
                texts = [*name.values(), answer.get("clinical_name")]
                found = {w for t in texts if isinstance(t, str) for w in names_in(t, split)}
                self._take(found)
                yield found, {k: v for k, v in answer.items() if k not in ("name", "clinical_name")}
            for x in answer.values():
                yield from self.add(x, split)

    def _take(self, found: set[Words]) -> None:
        self.names |= found
        for name in found:
            self._raw |= set(name)
            self._words |= {one(w) for w in name}
            levels = [w for w in name if _LEVEL.fullmatch(w)]
            self.levels |= set(levels)
            if len(levels) == 2:
                self._pairs.add(tuple(levels))

    # -- levels ----------------------------------------------------------------

    def level_given(self, words: list[str], gap: str) -> bool:
        """Whether the last of these words is a level in a name. ``gap``: the characters in front of it.
        Two levels joined to one ("L4-L5", "between L4 and L5") mean a disc, unless vertebrae are
        spoken of, and then that disc must have a name."""
        level = words[-1]
        if level not in self.levels:
            return False
        first = 0
        if gap.strip() in ("-", "–", "—", "/"):
            first = 2
        elif words[-2:-1] in (["y"], ["and"]) and words[-4:-3] in (["entre"], ["between"]):
            first = 3
        if not first or len(words) < first or not _LEVEL.fullmatch(words[-first]):
            return True
        if (words[-first], level) in self._pairs:
            return True
        before = words[-first - 5 : -first]
        return any(_is(w, _VERTEBRA) for w in before) and not any(_is(w, _DISC) for w in before)

    # -- sides -----------------------------------------------------------------

    def all_on(self, side: str) -> bool:
        """Whether every name that holds a side holds this one."""
        sides = [sides_in(list(n)) for n in self.names]
        return {side} in sides and all(x in (set(), {side}) for x in sides)

    # -- body parts --------------------------------------------------------------

    def knows(self, body_part: str) -> bool:
        """Whether every word of it is in a name, or is a general word for one."""
        return all(
            one(w) in self._words
            or any(_is(w, terms) and find_terms(of, list(self._raw)) for terms, of in _GENERAL)
            for w in body_part.split()
        )

    def allows(self, body_part: str, pieces: list[Piece], before_call: bool) -> bool:
        """``body_part``: the word that the explain checker reports. It reports one of a group of
        words, so all words of that group are looked at, wherever they stand."""
        groups = load("anatomy_terms.json")["groups"]
        group = next(g for g in groups if body_part in find_terms(g, body_part.split()))
        seen = False
        sentences = sentences_of(pieces)
        for s, following in zip(sentences, [*sentences[1:], None], strict=True):
            for found in find_terms(group, s.words):
                seen = True
                if self.knows(found) or (following and _could_not(s, following, found)):
                    continue
                said = found.split()
                if not all(one(w) in self._asked for w in said):
                    return False
                n = len(said)
                places = [i for i in range(len(s.words)) if s.words[i : i + n] == said]
                gaps = [p.before for p in s.pieces]
                # A tool's word for the kind of scan ("MR") stands there as a term.
                last = [p.words[-1] for p in s.pieces]
                if not all(
                    _without_a_claim(last, gaps, i, i + n, s.question, before_call) for i in places
                ):
                    return False
        return seen or self.knows(body_part)


def _could_not(s: Any, following: Any, body_part: str) -> bool:
    """ "Add ligaments. «The software cannot label ligaments yet.»": a wish that the sentence of a tool or
    a skill right behind it answers with no."""
    quoted = following.pieces[0]
    return (
        _is(s.words[0], _WISHES)
        and not _VERBS.intersection(s.words)
        and quoted.kind == "quote"
        and not NO.isdisjoint(quoted.words)
        and set(body_part.split()) <= set(quoted.words)
    )


def _without_a_claim(
    words: list[str], gaps: list[str], i: int, end: int, question: bool, before_call: bool
) -> bool:
    """Whether the body part at ``i`` is only spoken of: "an MR of the knee", "cannot label the bones
    of the wrist", or in a question. It must close its clause, so that nothing is said of it."""
    if end < len(words):
        after = words[end]
        if re.match(r"\s*[,;:)]", gaps[end]):
            closed = after not in _NEW_CLAUSE | _VERBS
        else:
            closed = after in _GOES_ON and words[end + 1 : end + 2] not in [[v] for v in _VERBS]
        if not closed:
            return False
    if question:
        return True
    start = i - 1 if i and words[i - 1] in _OWNERS else i
    if start >= 2 and words[start - 1] in _OF:
        made_of = words[start - 2]
        if _is(made_of, _SCANS) or (before_call and _is(made_of, _MADE_HERE)):
            return True
    for j in range(i - 1, -1, -1):
        if words[j] in _NEW_CLAUSE or re.search(r"[,;:()]", gaps[j + 1]):
            return False
        if words[j] in NO:
            between = words[j + 1 : i]
            return any(_is(w, _NAMING) for w in between) and not find_terms(TURNS, between)
    return False


__all__ = ["Named"]
