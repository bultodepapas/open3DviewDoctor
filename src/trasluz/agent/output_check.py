"""What a model says in its own words, looked at before a person reads it.

The rules and word lists are the explain stage's: this module asks its public checker. That
checker was made for short texts built from placeholders. So first everything that a tool returned
word for word is set aside, and only the rest, the model's own words, is judged. The structural
rules of an explanation (required placeholders, reviewed sentences) do not apply to a chat.

It is a word check. docs/agent.md says what it cannot see.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Iterator
from typing import Any

from trasluz.explain import (
    ExplainResponse,
    Facts,
    ResponseSegment,
    build_request,
    check,
)
from trasluz.explain.phrases import Audience, Language, find_terms, fold, load, sides_in

#: Results that hold instructions for the agent. Their words are no statement about a study.
_INSTRUCTIONS = frozenset({"get_skills", "explain_request"})
#: Keys of a result whose value is text for a reader.
_SPOKEN = frozenset(
    {
        "en",
        "es",
        "clinical_name",
        "text",
        "summary",
        "limits",
        "not_assessed",
        "notice",
        "kind_note",
        "ai_label",
    }
)
_ID_KEYS = re.compile(r"id|.*_id")

#: Rules of the explain checker that make sense for free text. The first group is what
#: CLAUDE.md, rules 3 and 4, forbids: an application should not show such a text as it is.
_WITHHOLD = frozenset(
    {"forbidden_disease", "forbidden_normality", "forbidden_reassurance_or_alarm", "side"}
)
_MARK = frozenset(
    {
        "number",
        "unknown_structure",
        "negated_fact",
        "forbidden_comparison",
        "forbidden_advice",
        "forbidden_claim",
        "forbidden_modality",
        "forbidden_identity_or_date",
    }
)
_GIVEN = " {{given}} "
_WORD = re.compile(r"\d+(?:[.,]\d+)*(?![^\W_])|[^\W_]+(?:['’][^\W_]+)*")
_SENTENCE = re.compile(r"(?<=[.!?:;])\s+")
_LIST_MARK = re.compile(r"^[ \t]*(?:[-*+•]|\d{1,2}[.)])[ \t]+", re.MULTILINE)
#: Wording that a skill tells the agent to use word for word.
_APPROVED = re.compile(r"^> (?:EN|ES): (.+)$", re.MULTILINE)
_NOTHING = Facts(
    modality="other",
    best_possible_tier="D",
    limits=(),
    study_gates=(),
    overlay_reviewed=False,
    structures=(),
    quantities=(),
    not_assessed=(),
)

Words = tuple[str, ...]


def _number(text: str) -> str:
    return text.replace(",", ".")


def _words(text: str) -> list[tuple[str, int, int]]:
    """Folded words and figures, with their places in the text."""
    return [(_number(fold(m[0])), m.start(), m.end()) for m in _WORD.finditer(text)]


def _leaves(value: Any, key: str = "") -> Iterator[tuple[str, Any]]:
    if isinstance(value, dict):
        for k, v in value.items():
            yield from _leaves(v, k)
    elif isinstance(value, list):
        for v in value:
            yield from _leaves(v, key)
    else:
        yield key, value


class OutputCheck:
    """Collects what the tools returned in one session and compares the model's text with it."""

    def __init__(self, language: Language, audience: Audience):
        self._language = language
        self._request = build_request(_NOTHING, languages=(language,), audience=audience)
        self._given: dict[str, set[Words]] = {}  # by first word
        self._numbers: set[str] = set()
        self._ids: set[str] = set()

    def _add(self, text: str) -> None:
        for part in {text, *_SENTENCE.split(text)}:
            words = tuple(w for w, _, _ in _words(part))
            if part != text and len(words) < 2:
                continue  # a fragment, which could stand anywhere
            # A field that says only "left" gives no sentence the right to say it of anything.
            if not words or (len(words) == 1 and sides_in(list(words))):
                continue
            self._given.setdefault(words[0], set()).add(words)
            self._numbers |= {w for w in words if w[0].isdigit()}

    def add_instructions(self, text: str) -> None:
        for sentence in _APPROVED.findall(text):
            self._add(sentence)

    def add_result(self, tool: str, result_json: str) -> None:
        answer = json.loads(result_json)
        instructions = tool in _INSTRUCTIONS
        for key, value in _leaves(answer):
            if isinstance(value, str):
                if _ID_KEYS.fullmatch(key):
                    self._ids.add(fold(value))
                elif key == "instructions":
                    self.add_instructions(value)
                elif key in _SPOKEN and not instructions:
                    self._add(value)
            elif (
                isinstance(value, (int, float)) and not isinstance(value, bool) and not instructions
            ):
                self._numbers |= {str(value), f"{value:g}"}

    def _set_aside(self, text: str) -> tuple[str, list[str]]:
        """The model's own words, and the figures among them that no tool returned."""
        found = _words(text)
        units = load("number_words.json")["units"]
        out, unknown, end, i = [], [], 0, 0
        while i < len(found):
            word, start, stop = found[i]
            length = 0
            for words in self._given.get(word, ()):
                if (
                    len(words) > length
                    and tuple(w for w, _, _ in found[i : i + len(words)]) == words
                ):
                    length = len(words)
            replacement = _GIVEN
            if not length and any(c.isdigit() for c in word) and word not in ("2d", "3d"):
                length = 1
                if word in self._numbers:
                    following = found[i + 1][0] if i + 1 < len(found) else ""
                    length += bool(find_terms(units, [following]))
                else:
                    unknown.append(text[start:stop])
                    replacement = " "
            if length:
                out += [text[end:start], replacement]
                end = found[i + length - 1][2]
            i += length or 1
        return "".join([*out, text[end:]]), unknown

    def check(self, text: str) -> dict[str, Any]:
        """``verdict``: "clear", "mark" or "withhold", with one entry per problem."""
        text = unicodedata.normalize("NFC", text)
        text = "".join(c for c in text if unicodedata.category(c) != "Cf")  # invisible characters
        for identity in sorted(self._ids, key=len, reverse=True):
            whole = rf"(?<![^\W_]){re.escape(identity)}(?![^\W_])"
            text = re.sub(whole, " ", text, flags=re.IGNORECASE)
        text = re.sub(r"[*`#{}]", " ", _LIST_MARK.sub("", text))
        text = re.sub(r"(?<=\d)(?=(?:mm|cm|ml)\b)|(?<=\d)[x×](?=\d)", " ", text)
        own, unknown = self._set_aside(text)
        problems = [("number_not_given", f"'{n}'", "withhold") for n in dict.fromkeys(unknown)]
        response = ExplainResponse(
            request_id=self._request.request_id,
            model="chat",
            segments=[
                ResponseSegment(section="summary", structure_id=None, text={self._language: own})
            ],
        )
        for v in check(response, self._request).violations:
            if v.section != "summary" or v.rule not in _WITHHOLD | _MARK:
                continue
            problems.append((v.rule, v.detail, "withhold" if v.rule in _WITHHOLD else "mark"))
        levels = {level for _, _, level in problems}
        verdict = next((x for x in ("withhold", "mark") if x in levels), "clear")
        return {
            "verdict": verdict,
            "problems": [{"rule": r, "detail": d, "level": x} for r, d, x in problems],
        }
