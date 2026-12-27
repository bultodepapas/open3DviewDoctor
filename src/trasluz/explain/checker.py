"""The guardrail between a writer and a reader.

It does not know or care who wrote the text: templates, a hosted model, a local model
and a stand-in all pass through here. It never repairs a text. Any violation rejects
the whole answer and the caller falls back to the templates.

The real barrier is the list of reviewed sentences: a writer may type only those, and
place the facts in them. A list of forbidden words can never be complete ("the bone is
thinning"), and reviewed words can still form a sentence that hints at a finding ("the
scan shows it the way it is made to be"). The word lists serve to give precise reasons,
and as a second barrier.

The checker does not judge meaning, which is why text written by a model still needs a
person's approval.
"""

from __future__ import annotations

import re
import unicodedata
from functools import cache

from pydantic import BaseModel, ConfigDict

from .facts import Facts, StructureFact
from .phrases import (
    LANGUAGES,
    Bilingual,
    Language,
    anatomy_groups,
    find_terms,
    fold,
    load,
    sides_in,
    words,
)
from .provider import ExplainRequest, ExplainResponse, ResponseSegment
from .render import PLACEHOLDER, SegmentSpec, expansions, fill, segment_specs, token

_LETTERS = "abcdefghijklmnopqrstuvwxyz"
_ALLOWED_CHARACTERS = frozenset(
    _LETTERS + _LETTERS.upper() + "áéíóúüñÁÉÍÓÚÜÑ" + " .,;:()¿?¡!'\"’‘“”«»-–—"
)
_MARKUP = frozenset("<>&`*_#[]|~\\/@{}=+^$\n\r\t")
_DIMENSION = re.compile(r"(?<![^\W_])[23]D(?![^\W_])")
_GLUED = re.compile(r"[^\W\d_][.,;:!?()\"“”«»][^\W\d_]")
_ROMAN = re.compile(r"(?=[MDCLXVI]{2})M*(CM|CD|D?C{0,3})(XC|XL|L?X{0,3})(IX|IV|V?I{0,3})")
_ROMAN_LOWER = frozenset({"ii", "iii", "iv", "vi", "vii", "viii", "ix", "xi", "xii"})
_SINGLE_LETTERS = {"en": frozenset("a"), "es": frozenset("aeouy")}
_SENTENCE_END = re.compile(r"[.!?]")
#: One figure, or several joined by commas and one "and".
_FIGURES = re.compile(r"\{\{n\}\}(?: (?:(?:and|y) )?\{\{n\}\})*")

class Violation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    rule: str
    detail: str
    section: str | None = None
    structure_id: str | None = None
    language: Language | None = None


class Verdict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    accepted: bool
    violations: tuple[Violation, ...] = ()

    @classmethod
    def of(cls, violations: list[Violation]) -> Verdict:
        unique = tuple(dict.fromkeys(violations))
        return cls(accepted=not unique, violations=unique)

    @property
    def rules(self) -> set[str]:
        return {v.rule for v in self.violations}


Problem = tuple[str, str]  # rule, detail
_BREAK = "|"  # stands between pieces; it matches no list entry


def _literal(text: str) -> re.Pattern[str]:
    body = r"\s+".join(re.escape(part) for part in text.split())
    return re.compile(rf"(?<![^\W_]){body}(?![^\W_])", re.IGNORECASE)


class _Prose:
    """What the writer typed, split at the placeholders so words never join across one."""

    def __init__(self, text: str):
        self.pieces = PLACEHOLDER.split(text)[::2]
        self.words = [w for p in self.pieces for w in [*words(p), _BREAK]]
        # The same text with hyphens and apostrophes inside words removed, so that
        # "nor-mal" is read as "normal".
        joined = [re.sub(r"(?<=[^\W\d_])['’\-–—](?=[^\W\d_])", "", p) for p in self.pieces]
        self.joined = [w for p in joined for w in [*words(p), _BREAK]]

    def find(self, terms: list[str]) -> list[str]:
        hits = find_terms(terms, self.words) + find_terms(terms, self.joined)
        return list(dict.fromkeys(hits))

    def sides(self) -> set[str]:
        return sides_in(self.words + self.joined)

    def body_parts(self) -> dict[int, str]:
        return anatomy_groups(self.words + self.joined)


def _check_characters(text: str) -> list[Problem]:
    problems: list[Problem] = []
    for c in sorted(set(text) - _ALLOWED_CHARACTERS):
        name = f"U+{ord(c):04X} {unicodedata.name(c, 'unnamed')}"
        plain = unicodedata.normalize("NFKC", c)
        if unicodedata.numeric(c, None) is not None or any(p.isdigit() for p in plain):
            problems.append(("number", f"digit outside a placeholder: {name}"))
        elif c in _MARKUP:
            problems.append(("markup", f"character used for markup or links: {name}"))
        else:
            problems.append(("character", f"character not allowed: {name}"))
    if match := _GLUED.search(text):
        problems.append(("character", f"punctuation inside a word: '{match.group()}'"))
    return problems


@cache
def _compound_number(language: Language) -> re.Pattern[str]:
    simple = {fold(w) for w in load("number_words.json")[language] if w.isalpha()}
    return re.compile(f"(?:{'|'.join(sorted(simple, key=len, reverse=True))}){{2,}}")


def _patterns(entry: dict[str, list[str]], language: Language) -> list[str]:
    """Both languages' words, because a text can hide a word in the other language."""
    own_only = load("forbidden_terms.json")["only_own_language"]
    other: Language = "es" if language == "en" else "en"
    return entry[language] + [t for t in entry[other] if t not in own_only]


def _check_numbers(prose: _Prose, language: Language) -> list[Problem]:
    entry = load("number_words.json")
    problems = [
        ("number", f"number word outside a placeholder: '{hit}'")
        for hit in prose.find(_patterns(entry, language))
    ]
    problems += [
        ("number", f"unit outside a placeholder: '{hit}'")
        for hit in prose.find(entry["units"])
    ]
    problems += [
        ("number", f"number word outside a placeholder: '{t}'")
        for t in prose.joined
        if _compound_number(language).fullmatch(t)
    ]
    for piece in prose.pieces:
        for raw in re.findall(r"[^\W\d_]+", piece):
            if _ROMAN.fullmatch(raw) or raw in _ROMAN_LOWER:
                problems.append(("number", f"Roman numeral: '{raw}'"))
    return problems


def _check_single_letters(prose: _Prose, language: Language) -> list[Problem]:
    return [
        ("abbreviation", f"single letter used as a word: '{t}'")
        for t in prose.words
        if len(t) == 1 and t != _BREAK and t not in _SINGLE_LETTERS[language]
    ]


def _check_word_list(prose: _Prose, section: str, language: Language) -> list[Problem]:
    problems = []
    for name, category in load("forbidden_terms.json")["categories"].items():
        if section not in category.get("sections", (section,)):
            continue
        hits = prose.find(_patterns(category, language))
        problems += [(f"forbidden_{name}", f"'{hit}'") for hit in hits]
    return problems


def _check_language(prose: _Prose, language: Language) -> list[Problem]:
    tokens = [t for t in prose.words if t != _BREAK]
    if len(tokens) < 6:
        return []
    other: Language = "es" if language == "en" else "en"
    common = load("function_words.json")["common"]
    own = sum(t in common[language] for t in tokens)
    foreign = sum(t in common[other] for t in tokens)
    if own <= foreign or own * 12 < len(tokens):
        return [("wrong_language", f"the text does not read as '{language}'")]
    return []


def _names(s: StructureFact) -> list[str]:
    return [s.name_en, s.name_es, s.clinical_name]


def _check_vocabulary(prose: _Prose, language: Language) -> list[Problem]:
    """Runs last. A side or body part still here agrees with the facts: its own rule saw it."""
    allowed = {_BREAK, *load("allowed_words.json")[language]}
    unknown = [
        w
        for w in dict.fromkeys(prose.words)
        if w not in allowed and not sides_in([w]) and not anatomy_groups([w])
    ]
    return [("unreviewed_word", f"not in the reviewed vocabulary: '{w}'") for w in unknown]


def _shape(sentence: str) -> str:
    """A sentence as folded words and kinds of placeholder. Question and exclamation marks
    stay, because they change what a sentence says; other punctuation does not count."""
    parts = PLACEHOLDER.split(_DIMENSION.sub(" threedimensional ", sentence))
    tokens: list[str] = []
    for i, part in enumerate(parts):
        if i % 2:
            tokens.append(token(part.split(":")[0]))
        else:
            for piece in re.split(r"([!?¿¡])", part):
                tokens += [piece] if piece in tuple("!?¿¡") else words(piece)
    return _FIGURES.sub("{{n}}", " ".join(tokens))


@cache
def _reviewed_shapes(section: str, language: Language) -> frozenset[str]:
    return frozenset(_shape(s.rstrip(".")) for s in load("sentences.json")[section][language])


def _check_sentences(text: str, section: str, language: Language) -> list[Problem]:
    """Typed words appear only in reviewed sentences. Placeholders alone need no review."""
    reviewed = _reviewed_shapes(section, language)
    return [
        ("unreviewed_sentence", f"not one of the reviewed sentences: '{sentence.strip()[:80]}'")
        for sentence in text.split(".")
        if (shape := _shape(sentence)) not in reviewed
        and not all(t.startswith("{{") for t in shape.split())
    ]


class _Checker:
    def __init__(self, request: ExplainRequest):
        self.facts: Facts = request.facts
        self.languages = request.languages
        # Recomputed from the facts: the request's own lists are for the writer.
        self.wording: dict[str, Bilingual] = expansions(request.facts, request.audience)
        self.specs = {
            (s.section, s.structure_id): s for s in segment_specs(request.facts, request.audience)
        }
        self.groups = {
            s.id: set().union(*(anatomy_groups(words(n)) for n in _names(s)))
            for s in request.facts.structures
        }

    def _canonical(self, text: str, spec: SegmentSpec, language: Language) -> str:
        """Approved wording typed out in full counts as its placeholder. A tier or state
        label that does not belong here becomes ``{{foreign:…}}``."""
        usable = [*spec.required, *spec.optional]
        literals: list[tuple[str, str]] = []
        own_labels = set()
        for name in usable:
            if name.startswith("n:"):
                continue  # digits come only from a real placeholder
            literals.append((self.wording[name][language], name))
            if name.startswith(("tier:", "state:")):
                own_labels.add(self.wording[name][language])
            if name.startswith("name:"):
                s = self.facts.structure(name.removeprefix("name:"))
                literals += [(n, name) for n in _names(s)]
        for kind in ("tier", "state"):
            for key, label in load("phrases.json")[kind].items():
                literals += [
                    (label[lang], f"foreign:{kind}_{key.lower()}")
                    for lang in LANGUAGES
                    if label[lang] not in own_labels
                ]
        for literal, name in sorted(literals, key=lambda x: -len(x[0])):
            pieces = re.split(r"(\{\{[^{}]*\}\})", text)
            pieces[::2] = [_literal(literal).sub(token(name), p) for p in pieces[::2]]
            text = "".join(pieces)
        return text

    def _check_placeholders(self, raw: str, spec: SegmentSpec) -> list[Problem]:
        problems = []
        for name in dict.fromkeys(PLACEHOLDER.findall(raw)):
            if name not in self.wording:
                problems.append(("unknown_placeholder", token(name)))
            elif name not in spec.required and name not in spec.optional:
                problems.append(("placeholder_not_allowed", f"{token(name)} in this segment"))
        return problems

    def _check_required(self, used: set[str], spec: SegmentSpec) -> list[Problem]:
        kinds = {"tier": "missing_label", "state": "missing_label", "reasons": "missing_reason"}
        return [
            (
                f"missing_{name}" if spec.verbatim else kinds.get(name.split(":")[0], "missing_fact"),
                f"{token(name)} is required",
            )
            for name in spec.required
            if name not in used
        ]

    def _check_negation(self, text: str) -> list[Problem]:
        problems = []
        negators = load("function_words.json")["negators"]
        for sentence in _SENTENCE_END.split(text):
            parts = PLACEHOLDER.split(sentence)
            for i in range(1, len(parts), 2):
                name = parts[i]
                if name.startswith("name:"):
                    continue
                near = words(parts[i - 1])[-3:] + words(parts[i + 1])[:3]
                if hits := [w for w in near if w in negators]:
                    problems.append(("negated_fact", f"'{hits[0]}' next to {token(name)}"))
        return problems

    def _check_side_words(self, prose: _Prose, spec: SegmentSpec) -> list[Problem]:
        side = self.facts.structure(spec.structure_id).side if spec.structure_id else None
        return [
            ("side", f"states '{found}', the facts say '{side or 'no side here'}'")
            for found in sorted(prose.sides())
            if found != side
        ]

    def _check_body_parts(self, prose: _Prose, spec: SegmentSpec) -> list[Problem]:
        everything = set().union(*self.groups.values())
        # Outside its own segment a structure is not named: the text could pair it with a
        # state that belongs to another one.
        allowed = self.groups[spec.structure_id] if spec.structure_id else set()
        return [
            (
                "wrong_structure" if group in everything else "unknown_structure",
                f"names a body part that this segment is not about: '{hit}'",
            )
            for group, hit in prose.body_parts().items()
            if group not in allowed
        ]

    def _sides_stated(self, text: str) -> set[str]:
        stated = _Prose(text).sides()
        for name in PLACEHOLDER.findall(text):
            if name.startswith("name:"):
                stated |= {self.facts.structure(name.removeprefix("name:")).side or "none"}
        return stated - {"none"}

    def _check_text(
        self, raw: str, spec: SegmentSpec, language: Language
    ) -> tuple[list[Problem], str]:
        """Problems of one text, and its canonical form for the comparison of languages."""
        raw = unicodedata.normalize("NFC", raw)
        problems = self._check_placeholders(raw, spec)
        text = self._canonical(raw.strip(), spec, language)
        used = PLACEHOLDER.findall(text)
        problems += self._check_required(set(used), spec)
        if spec.verbatim:
            if not problems and text != token(spec.required[0]):
                problems.append(("altered_statement", "nothing may be added to this statement"))
            return problems, text
        problems += [
            ("label_contradiction", f"a label that the facts do not give here: {name}")
            for name in dict.fromkeys(used)
            if name.startswith("foreign:")
        ]
        prose = _Prose(_DIMENSION.sub("", text))
        problems += [p for piece in prose.pieces for p in _check_characters(piece)]
        problems += _check_numbers(prose, language)
        problems += _check_single_letters(prose, language)
        problems += self._check_side_words(prose, spec)
        problems += self._check_body_parts(prose, spec)
        problems += _check_word_list(prose, spec.section, language)
        problems += self._check_negation(text)
        problems += _check_language(prose, language)
        if not problems:
            length = len(fill(raw, self.wording, language))
            if length > spec.max_chars:
                problems.append(("too_long", f"{length} characters, limit {spec.max_chars}"))
        if not problems:  # otherwise a more precise reason is already there
            problems += _check_vocabulary(prose, language)
        if not problems:
            problems += _check_sentences(text, spec.section, language)
        return problems, text

    def _check_agreement(self, texts: dict[Language, str]) -> list[Problem]:
        """The English and Spanish texts must state the same sides, labels and facts."""
        if len(texts) < 2:
            return []
        problems = []
        sides = {lang: self._sides_stated(t) for lang, t in texts.items()}
        if sides["en"] != sides["es"]:
            shown = {lang: sorted(s) or ["none"] for lang, s in sides.items()}
            detail = f"sides differ: en {shown['en']}, es {shown['es']}"
            problems.append(("language_disagreement", detail))
        used = {
            lang: {n for n in PLACEHOLDER.findall(t) if not n.startswith("name:")}
            for lang, t in texts.items()
        }
        if difference := used["en"] ^ used["es"]:
            detail = f"only one language states: {', '.join(sorted(difference))}"
            problems.append(("language_disagreement", detail))
        return problems

    def _check_segment(self, segment: ResponseSegment, spec: SegmentSpec) -> list[Violation]:
        def violation(problem: Problem, language: Language | None = None) -> Violation:
            return Violation(
                rule=problem[0], detail=problem[1], section=spec.section,
                structure_id=spec.structure_id, language=language,
            )

        if set(segment.text) != set(self.languages):
            wanted = ", ".join(self.languages)
            return [violation(("languages", f"a text is needed for exactly: {wanted}"))]
        found: list[Violation] = []
        canonical: dict[Language, str] = {}
        for language, raw in segment.text.items():
            problems, canonical[language] = self._check_text(raw, spec, language)
            found += [violation(p, language) for p in problems]
        if spec.verbatim:
            return found  # already compared with the approved statement, word for word
        return found + [violation(p) for p in self._check_agreement(canonical)]

    def check(self, response: ExplainResponse) -> list[Violation]:
        found: list[Violation] = []
        seen: set[tuple[str, str | None]] = set()
        for segment in response.segments:
            key = (segment.section, segment.structure_id)
            place = {"section": segment.section, "structure_id": (segment.structure_id or "")[:20]}
            if key not in self.specs:
                detail = "the request has no such segment"
                found.append(Violation(rule="extra_segment", detail=detail, **place))
            elif key in seen:
                found.append(Violation(rule="duplicate_segment", detail="appears twice", **place))
            else:
                found += self._check_segment(segment, self.specs[key])
            seen.add(key)
        for section, structure_id in self.specs.keys() - seen:
            rule = f"missing_{section}" if section in ("notice", "not_assessed") else "missing_segment"
            found.append(
                Violation(rule=rule, detail="the segment is absent", section=section,
                          structure_id=structure_id)
            )
        return found


def check(response: ExplainResponse, request: ExplainRequest) -> Verdict:
    """Accept or reject a response as a whole, with one precise entry per violation."""
    violations: list[Violation] = []
    if response.request_id != request.request_id:
        violations.append(
            Violation(rule="request_mismatch", detail="the response answers another request")
        )
    return Verdict.of(violations + _Checker(request).check(response))
