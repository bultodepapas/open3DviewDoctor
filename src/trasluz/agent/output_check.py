"""What a model says in its own words, looked at before a person reads it.

A chat answer is mostly quotation. So first everything that a tool returned in this session is set
aside, and only the rest, the model's own words, is judged:

- **Terms** (a name, a label, a count, the name of a view) may stand inside a sentence.
- **Sentences** (a warning, where the camera stands, the next step) count as quoted only from
  beginning to end: "It is not true that …" in front of one makes it the model's own words.
- **Items of "not assessed"** name diseases. They count only in a list that says so.

"The camera on the left" is no side of a body. It passes only beside a call that orders that view.

A sentence that is nearly a tool's, but not quite, is reported as altered. The word lists and the
rules for the rest are the explain stage's: this module asks its public checker, and leaves out
what is plain connecting language in a conversation.

Where the model may work on shapes, ``modelling_check`` judges the words of that work.

It is a word check. docs/agent.md says what it cannot see.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter
from collections.abc import Collection, Iterator
from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import cache
from itertools import pairwise
from typing import Any

from trasluz.explain import (
    ExplainResponse,
    Facts,
    ResponseSegment,
    build_request,
    check,
)
from trasluz.explain.phrases import LANGUAGES, Audience, Language, find_terms, fold, load, sides_in
from trasluz.tools import wording
from trasluz.tools.schemas import PRESETS

from .modelling_check import KEEPS, NOT_SIZES, ModellingCheck, Piece
from .named import Named

#: Results that hold instructions for the agent. Their words are no statement about a study.
_INSTRUCTIONS = frozenset({"get_skills", "explain_request"})
_ORDERS = frozenset({"render_view", "render_context", "render_turntable", "render_look"})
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
        "draft_note",
        "ai_label",
    }
)
_RANKS = frozenset({"rank_by_model_volume", "largest_by_model_volume"})
_ID_KEYS = re.compile(r"id|.*_id")
_SHORT_ID = re.compile(r"[a-z]\d+")

#: Rules of the explain checker that make sense for free text. The first group is what
#: CLAUDE.md, rules 3 and 4, forbids: an application should not show such a text as it is.
_WITHHOLD = frozenset(
    {"forbidden_disease", "forbidden_normality", "forbidden_reassurance_or_alarm", "side"}
)
_MARK = frozenset(
    {
        "unknown_structure",
        "negated_fact",
        "forbidden_comparison",
        "forbidden_advice",
        "forbidden_claim",
        "forbidden_modality",
        "forbidden_identity_or_date",
    }
)
#: Entries of those lists that a conversation needs: who must do what, and approvals.
_PLAIN = [
    *("debe", "deben", "debes", "deberia*", "debera*", "tiene que", "tienen que", "hay que"),
    *("necesit*", "es necesario", "conviene", "consult*", "pregunt*", "pida", "pedir"),
    *("solicit*", "por favor", "asegur*", "evitar", "aprob*", "ya puede"),
    *("should*", "must", "need", "needs", "needed", "have to", "has to", "ask", "please"),
    *("make sure", "you may", "you can now", "approv*"),
]
#: Of the largest structure, once a tool gave an order by size.
_LARGEST = ["largest", "biggest", "mas grande*"]
#: Number words that are no whole number: always only marked.
_PARTS = [
    *("half", "halves", "third", "thirds", "quarter*", "percent*", "per cent", "double*"),
    *("triple*", "medio", "media", "medios", "medias", "mitad*", "tercio*", "doble*"),
    *("por ciento", "porcentaje*"),
]
_CARDINALS = {
    "en": "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen twenty",
    "es": "cero uno dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce "
    "quince dieciseis diecisiete dieciocho diecinueve veinte",
}
_ORDINALS = {
    "en": "first second third fourth fifth sixth seventh eighth ninth tenth",
    "es": "primer segund tercer cuart quint sext septim octav noven decim",
}
_TWO = ("both", "couple", "twice", "pair", "ambos", "ambas", "par")
_BIG = [
    *("thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety", "hundred*"),
    *("thousand*", "million*", "dozen*", "veinti*", "treinta", "cuarenta", "cincuenta"),
    *("sesenta", "setenta", "ochenta", "noventa", "cien", "ciento", "cientos", "*cientos"),
    *("*cientas", "quinient*", "mil", "miles", "millon*", "docena*", "decena*", "centena*"),
]
#: Where a camera stands, in the model's own words: "la cámara a la izquierda", "views from the
#: front, the left and the right". From the noun to the side there are only words of this list.
_CAMERAS = frozenset(
    {
        *("camera", "cameras", "camara", "camaras", "view", "views", "vista"),
        *("vistas",),
    }
)
#: These need a "from" on the way: "the picture on the left" says nothing about a camera.
_PICTURES = frozenset(
    {
        *("picture", "pictures", "image", "images", "imagen", "imagenes"),
    }
)
_FROM = frozenset(("from", "desde"))
_CAMERA_PATH = _CAMERAS | frozenset(
    {
        *("is", "are", "stands", "stand", "placed", "will", "be", "on", "at", "from"),
        *("to", "the", "its", "side", "and", "front", "back", "behind", "above"),
        *("below", "one", "another", "esta", "estan", "estara", "estaran"),
        *("colocada", "ubicada", "a", "al", "en", "desde", "por", "la", "las", "el"),
        *("su", "lado", "y", "de", "del", "frente", "espaldas", "delante", "detras"),
        *("arriba", "abajo", "una", "otra"),
    }
)
#: What may follow a side. Not a noun: "the view on the left kidney" is about a body.
_AFTER_A_SIDE = _CAMERAS | frozenset(
    {
        *("side", "and", "y", "as", "como", "then", "luego", "para", "so", "with"),
        *("con", "front", "back", "frente", "from", "desde", "here", "aqui", "now", "ahora"),
    }
)
#: "From the left to view here", "from the left for you to look at".
_TO_LOOK = frozenset(
    {
        *(("to", "view"), ("to", "see"), ("to", "look"), ("to", "show"), ("for", "you")),
    }
)
_OF = frozenset(("of", "de", "del"))
_OF_WHAT = frozenset(
    {
        *("patient", "model", "test", "paciente", "modelo", "objeto", "frente"),
        *("espaldas",),
    }
)
_VIEW_OF = {
    **dict.fromkeys(("left", "izquierda", "izquierdo"), "left"),
    **dict.fromkeys(("right", "derecha", "derecho"), "right"),
}
#: Between the noun and "from": "a picture of the model from the left". Names of structures as well.
_PICTURE_OF = _OF | {"model", "modelo", "3d", "this", "that", "este", "ese", "esa", "esta"}
_PICTURE_REACH = 9
#: "Named as of the right side: right upper arm bone, …": what stands before the side, and after it.
_ON_THE_SIDE = (
    *((("del", "lado"), ()), (("en", "el", "lado"), ()), (("de", "lado"), ())),
    *(((p, "the"), ("side",)) for p in ("on", "of")),
    *((("as",), ()), (("as",), ("sided",)), (("como",), ())),
)
_NAMED_SO = ["nombr*", "etiquet*", "label*", "name", "names", "named", "llama*"]
_LIST_WORDS = frozenset(("y", "e", "and", "the", "el", "la", "los", "las"))
#: "Were left out", and not "left out of place".
_LEAVES = frozenset(
    {
        *("was", "were", "is", "are", "be", "been", "being", "have", "has", "had", "not", "also"),
        *("i", "we", "it", "they", "software", "program", "both", "all", "deliberately"),
    }
)
_OUT_OF = frozenset(("place", "line", "joint", "position", "alignment", "shape", "socket"))
#: "I left it as it is", "nothing of note was left of them".
_LEFT_REACH = 5
_LEFT_WHAT = frozenset(("it", "them", "this", "that", "these", "those", "the", "all", "both"))
_NOTHING_LEFT = frozenset(("nothing", "none", "little"))
_LEFT_OF = (["of", "it"], ["of", "them"], ["of", "that"], ["of", "this"])
_STRUCTURES = ("structure", "structures", "estructura", "estructuras")

_TERM = " {{given}} "
#: The explain checker does not mind a negation beside a name: "the femur is not in focus".
_NAME = " {{name:given}} "
_QUOTED = " . "

_WORD = re.compile(r"\d+(?:[.,]\d+)*(?![^\W_])|[^\W_]+(?:['’][^\W_]+)*")
_SENTENCE = re.compile(r"(?<=[.!?])\s+")
_CLAUSE = re.compile(r"(?<=[:;])\s+|, (?:so|así que) ")
#: Between two words: here a sentence, a list item or a clause may begin or end.
_BREAK = re.compile(r"[\n|()–—]|[.!?:;…][\"”»’')]*\s")
_LIST_MARK = re.compile(r"^[ \t]*(?:>[ \t]*)?(?:[-*+•]|\d{1,2}[.)])[ \t]+", re.MULTILINE)
#: "Now then", and an approval: "bien" and "bueno" say nothing of a health here.
_NO_JUDGEMENT = re.compile(
    r"(?:^|(?<=[.!?\n] ))ahora bien(?=,)|(?<=\bvisto) bueno\b", re.IGNORECASE
)
#: What may stand before a quoted sentence without changing it.
_LEADS = frozenset(
    {
        *(("por", "ahora"), ("de", "momento"), ("for", "now"), ("so", "far")),
        *(("y",), ("tambien",), ("ademas",), ("recuerde", "que"), ("tenga", "en", "cuenta", "que")),
        *(("and",), ("also",), ("note", "that"), ("please", "note", "that"), ("remember", "that")),
    }
)
#: "I chose it because": the model's own choice, which no tool can give or contradict. Nothing else may
#: stand there: with the name of a structure it would say that the quoted words are about that one.
_CHOSE = re.compile(
    r"(?:(?:yo|i|lo|la|los|las) )*(?:elegi|elijo|escogi|escojo|chose|choose|picked)"
    r"(?: (?:it|them|esa parte|esta parte|that part|this part))? (?:porque|because)"
)
_OPENING, _CLOSING = re.compile(r"\s*[«“\"]"), re.compile(r"[.!?…]?[»”\"]")
_SENTENCE_ENDS = re.compile(r"[\n|]|[.!?…][\"”»’')]*\s")
#: Says that what follows was not looked at.
_NOT_ASSESSED = (
    *(("no", "se", "evaluo"), ("no", "se", "evaluaron"), ("sin", "evaluar")),
    *(("not", "assessed"), ("did", "not", "assess")),
)
#: So many of the model's own words may stand between that and the items.
_LEAD_REACH = 6
#: From this likeness on (0 to 1, by words in the same order) a sentence is taken for a tool's with a
#: change. In the recorded chat (tests/agent/recorded) the model's own sentences reach at most 0.56,
#: and the altered copies in the tests start at 0.70.
ALTERED_FROM = 0.65
_ALTERED_WORDS = 5
#: Words that turn a statement round.
_POLAR = frozenset(
    {
        *("no", "not", "nor", "never", "none", "nothing", "nobody", "without", "cannot"),
        *("isn't", "aren't", "wasn't", "didn't", "don't", "can't"),
        *("ni", "nunca", "nada", "nadie", "ningun", "ninguno", "ninguna", "sin", "tampoco"),
    }
)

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
_Problem = tuple[str, str, str]  #: rule, detail, level
_Found = tuple[_Problem, int]  #: a problem, and a place in the sentence that has it
_Stretch = tuple[str, int, int]  #: a stretch of the text that is judged, from, to
#: A sentence that is named to the model is cut here.
_SHOWN = 300


@dataclass(frozen=True)
class _Token:
    word: str
    start: int
    end: int
    opens: bool  #: something may begin here
    closes: bool  #: something may end here


def _number(text: str) -> str:
    return text.replace(",", ".")


def _tokens(text: str) -> list[_Token]:
    """Folded words and figures, with their places and whether a sentence may begin or end there."""
    found = list(_WORD.finditer(text))
    gaps = [bool(_BREAK.search(text, a.end(), b.start())) for a, b in pairwise(found)]
    return [
        _Token(_number(fold(m[0])), m.start(), m.end(), opens, closes)
        for m, opens, closes in zip(found, [True, *gaps], [*gaps, True], strict=False)
    ]


def _words(text: str) -> Words:
    return tuple(_number(fold(m[0])) for m in _WORD.finditer(text))


def _parts(text: str) -> Iterator[Words]:
    """The sentences and clauses of a tool's text."""
    for sentence in _SENTENCE.split(text.strip()):
        yield _words(sentence)
        yield from (p for p in map(_words, _CLAUSE.split(sentence)) if len(p) > 1)


def _sentence_begin(text: str, tokens: list[_Token], i: int) -> int:
    while i and not _SENTENCE_ENDS.search(text, tokens[i - 1].end, tokens[i].start):
        i -= 1
    return i


def _spans(text: str) -> list[tuple[int, int]]:
    """From where to where each sentence goes, up to the next one."""
    tokens = _tokens(text)
    begins = [i for i in range(len(tokens)) if _sentence_begin(text, tokens, i) == i]
    starts = [0, *(tokens[i].start for i in begins[1:])]
    return list(zip(starts, [*starts[1:], len(text)], strict=True))


def _part_of(own: list[_Stretch], begin: int, end: int) -> str:
    """What is judged of one sentence of the text. A stretch that stands for a tool's words has not
    the length of what it stands for, and belongs where it begins."""
    parts = []
    for words, a, b in own:
        if len(words) == b - a:
            parts.append(words[max(begin - a, 0) : max(end - a, 0)])
        elif begin <= a < end:
            parts.append(words)
    return "".join(parts)


def _as_written(written: str, text: str, spans: list[tuple[int, int]]) -> list[str]:
    """Those sentences of ``text`` as the model wrote them, with its ids and its markup."""
    here, there = _tokens(text), _tokens(written)
    matcher = SequenceMatcher(None, [t.word for t in here], [t.word for t in there], False)
    place = {a + k: b + k for a, b, n in matcher.get_matching_blocks() for k in range(n)}
    found = []
    for begin, end in spans:
        same = [place[i] for i, t in enumerate(here) if begin <= t.start < end and i in place]
        if not same:
            found.append(" ".join(text[begin:end].split()))
            continue
        ends = _SENTENCE_ENDS.search(written, there[same[-1]].end)
        shown = written[there[same[0]].start : ends.end() if ends else len(written)]
        found.append(" ".join(shown.split()).rstrip("|* "))
    return [s if len(s) <= _SHOWN else f"{s[:_SHOWN]}…" for s in found]


def _leaves(value: Any, key: str = "") -> Iterator[tuple[str, Any]]:
    if isinstance(value, dict):
        for k, v in value.items():
            yield from _leaves(v, k)
    elif isinstance(value, list):
        if len(value) > 1:
            yield "", len(value)  # "two studies" restates a list of two
        for v in value:
            yield from _leaves(v, key)
    else:
        yield key, value


@cache
def _values(language: Language) -> dict[str, int]:
    """Number words to their value. "once" is a number in Spanish only, "ten" in English only."""
    other: Language = "es" if language == "en" else "en"
    own_only = load("forbidden_terms.json")["only_own_language"]
    found = dict.fromkeys(_TWO, 2)
    for lang in (other, language):
        for value, word in enumerate(_CARDINALS[lang].split()):
            if lang == language or word not in own_only:
                found[word] = value
        for value, stem in enumerate(_ORDINALS[lang].split(), start=1):
            endings = ("", "o", "a", "os", "as") if lang == "es" else ("",)
            found |= {f"{stem}{e}": value for e in endings}
    return found


def _names_health(words: Words) -> bool:
    """Whether it holds a word that a reader could take for a finding or a judgement."""
    categories = load("forbidden_terms.json")["categories"]
    lists = [categories[c] for c in ("disease", "normality", "reassurance_or_alarm")]
    return any(find_terms(x[lang], list(words)) for x in lists for lang in LANGUAGES)


class _Phrases:
    """Word sequences, found by their first word."""

    def __init__(self) -> None:
        self._by_first: dict[str, set[Words]] = {}

    def add(self, words: Words) -> None:
        self._by_first.setdefault(words[0], set()).add(words)

    def __iter__(self) -> Iterator[Words]:
        for found in self._by_first.values():
            yield from found

    def lengths(self, tokens: list[_Token], i: int) -> list[int]:
        """Lengths of the phrases that begin at ``i``, longest first."""
        fits = [
            len(p)
            for p in self._by_first.get(tokens[i].word, ())
            if tuple(t.word for t in tokens[i : i + len(p)]) == p
        ]
        return sorted(fits, reverse=True)


class OutputCheck:
    """Collects what the tools returned in one session and compares the model's text with it.

    ``modelling``: the session has the ``model_*`` tools."""

    def __init__(self, language: Language, audience: Audience, *, modelling: bool = False):
        self._language = language
        self._modelling = ModellingCheck() if modelling else None
        self._request = build_request(_NOTHING, languages=(language,), audience=audience)
        self._terms, self._labels = _Phrases(), _Phrases()
        self._sentences, self._items = _Phrases(), _Phrases()
        self._numbers: set[str] = set()
        self._counts: set[str] = set()  # of structures
        self._ids: set[str] = set()
        self._named = Named()
        self._said_of: dict[Words, set[Words]] = {}  # a sentence, and the names it was said of
        self._questions: set[Words] = set()
        self._ranked = False
        # The name of a view says where the camera stands, also when the model offers one.
        for view in PRESETS["all"]:
            for text in wording.own("view", view).values():
                self._terms.add(_words(text))

    # -- what the tools said --------------------------------------------------

    def _add(self, text: str, *, label: bool = False) -> None:
        text = text.strip()
        words = _words(text)
        # A field that says only "left" gives no sentence the right to say it of anything.
        if not words or (len(words) == 1 and sides_in(list(words))):
            return
        self._numbers |= {w for w in words if w[0].isdigit()}
        if len(words) == 2 and words[0].isdigit() and words[1] in _STRUCTURES:
            self._counts.add(words[0])
        if text[-1] in ".!?":
            self._sentences.add(words)
        elif _names_health(words):
            self._items.add(words)
        elif len(words) > 12 or _CLAUSE.search(text):
            self._sentences.add(words)
        else:
            (self._labels if label else self._terms).add(words)
        for sentence in _SENTENCE.split(text):
            whole = _words(sentence)
            if whole and sentence[-1] == "?":
                self._questions.add(whole)
            if len(whole) > 1 and sentence[-1] in ".!?":
                self._sentences.add(whole)
            for clause in _CLAUSE.split(sentence):
                part = _words(clause)
                if len(part) > 1 and part != whole:
                    (self._items if _names_health(part) else self._sentences).add(part)

    def add_instructions(self, text: str) -> None:
        for sentence in _APPROVED.findall(text):
            self._add(sentence)

    def add_person(self, text: str) -> None:
        """What the person wrote. It gives no fact: a word for the look of a surface may be said
        back, to say that nobody here can judge it, and a body part as ``Named`` describes."""
        self._named.add_person(_words(text))
        if self._modelling:
            self._modelling.add_person(_words(text))

    def add_result(self, tool: str, result_json: str) -> None:
        answer = json.loads(result_json)
        if self._modelling:
            self._modelling.add(tool, answer, _words)
        if tool.startswith("model_"):
            answer = _without_readings(answer)
        for names, entry in self._named.add(answer, _words):
            for name in names:
                if len(name) > 1 or not sides_in(list(name)):
                    self._terms.add(name)
            for _, value in _leaves(entry):
                for said in _parts(value) if isinstance(value, str) else ():
                    self._said_of.setdefault(said, set()).update(names)
        instructions = tool in _INSTRUCTIONS
        labels = set() if instructions else _labels(answer)
        for key, value in _leaves(answer):
            if isinstance(value, str):
                self._ranked |= key in _RANKS
                if _ID_KEYS.fullmatch(key):
                    self._ids.add(fold(value))
                elif key == "instructions":
                    self.add_instructions(value)
                elif key in _SPOKEN and not instructions:
                    self._add(value, label=value in labels)
            elif (
                isinstance(value, (int, float)) and not isinstance(value, bool) and not instructions
            ):
                self._ranked |= key in _RANKS
                self._numbers |= {str(value), f"{value:g}"}

    # -- what the model says --------------------------------------------------

    @staticmethod
    def _as_a_reason(text: str, tokens: list[_Token], i: int, length: int) -> bool:
        """Whether those words stand in quotation marks after "I chose it because"."""
        begin = _sentence_begin(text, tokens, i)
        return bool(
            i
            and _CHOSE.fullmatch(" ".join(t.word for t in tokens[begin:i]))
            and _OPENING.fullmatch(text, tokens[i - 1].end, tokens[i].start)
            and _CLOSING.match(text, tokens[i + length - 1].end)
        )

    def _of_the_named(self, text: str, tokens: list[_Token], i: int, length: int) -> bool:
        """Whether those words follow the name of a structure and "which", and a tool said them of
        that structure: "the sacrum, which reaches the edge of the scan"."""
        if i < 2 or tokens[i - 1].word not in ("que", "which"):
            return False
        words = [t.word for t in tokens[: i - 1]]
        said_of = self._said_of.get(tuple(t.word for t in tokens[i : i + length]), ())
        names = [n for n in said_of if tuple(words[-len(n) :]) == n]
        if not names or "," not in text[tokens[i - 2].end : tokens[i - 1].start]:
            return False
        begin = _sentence_begin(text, tokens, i)
        return _POLAR.isdisjoint(words[begin:])

    def _restated(self, text: str, tokens: list[_Token], i: int) -> tuple[int, Piece] | None:
        """A whole sentence that says a decision of the tools again, see ``ModellingCheck``."""
        if not self._modelling or not tokens[i].opens:
            return None
        end = i + 1
        comma = 0
        while end < len(tokens):
            gap = text[tokens[end - 1].end : tokens[end].start]
            if _SENTENCE_ENDS.search(gap):
                break
            if gap.strip() not in ("", ","):
                return None
            if "," in gap and not comma:
                comma = end - i
            end += 1
        found = self._modelling.restates(tuple(t.word for t in tokens[i:end]), comma)
        before = text[tokens[i - 1].end if i else 0 : tokens[i].start]
        return found and (end - i, Piece(*found, before, tokens[i].start))

    def _match(self, text: str, tokens: list[_Token], i: int, lead_open: bool) -> tuple[int, str]:
        """How many words from ``i`` on are a tool's, and what stands for them."""

        def whole(length: int) -> bool:
            if not tokens[i + length - 1].closes:
                return False
            if self._as_a_reason(text, tokens, i, length):
                return True
            if self._of_the_named(text, tokens, i, length):
                return True
            begin = i
            while begin > 0 and not tokens[begin].opens and i - begin < 4:
                begin -= 1
            return begin == i or (
                tokens[begin].opens and tuple(t.word for t in tokens[begin:i]) in _LEADS
            )

        found = [(n, _QUOTED) for n in self._sentences.lengths(tokens, i) if whole(n)]
        if lead_open:
            found += [(n, _QUOTED) for n in self._items.lengths(tokens, i) if whole(n)]
        found += [(n, _TERM) for n in self._labels.lengths(tokens, i)]
        found += [(n, _NAME) for n in self._terms.lengths(tokens, i)]
        return max(found, key=lambda x: x[0], default=(0, ""))

    def _of_a_picture(self, text: str, tokens: list[_Token], i: int) -> bool:
        """Whether the "from" at ``i`` belongs to a picture: "a picture of the model from"."""
        for j in range(i - 1, max(-1, i - 1 - _PICTURE_REACH), -1):
            if re.search(r"[.!?;:\n]", text[tokens[j].end : tokens[j + 1].start]):
                return False
            word = tokens[j].word
            if word in _CAMERAS | _PICTURES:
                return True
            if word not in _CAMERA_PATH | _PICTURE_OF and not self._named.knows(word):
                return False
        return False

    def _camera(self, text: str, tokens: list[_Token], i: int, views: Collection[str]) -> int:
        """How many words from ``i`` on say that a camera stands where this answer orders it."""
        if not views or tokens[i].word not in _CAMERAS | _PICTURES | _FROM:
            return 0
        if tokens[i].word in _FROM and not self._of_a_picture(text, tokens, i):
            return 0
        length = 0
        started = tokens[i].word in _CAMERAS | _FROM
        for j in range(i + 1, len(tokens)):
            word = tokens[j].word
            if re.search(r"[.!?\n]", text[tokens[j - 1].end : tokens[j].start]):
                break
            started |= word in _FROM
            if word not in _VIEW_OF:
                if word not in _CAMERA_PATH:
                    break
                continue
            after = [t.word for t in tokens[j + 1 : j + 4]]
            ends = tokens[j].closes or text[tokens[j].end : tokens[j].end + 1] == ","
            goes_on = not ends and (
                after[0] in _AFTER_A_SIDE
                or tuple(after[:2]) in _TO_LOOK
                or (after[0] in _OF and not _OF_WHAT.isdisjoint(after[1:]))
            )
            if not started or _VIEW_OF[word] not in views or not (ends or goes_on):
                break
            length = j - i + 1
        return length

    def _side_of_the_names(
        self, text: str, tokens: list[_Token], i: int, pieces: list[Piece]
    ) -> int:
        """How many words from ``i`` on say the side that the names behind them carry: "the report
        names them as of the right side: right upper arm bone, right shoulder blade". Only after a
        tool's warning about the sides in the same answer, only if every name that the tools gave
        with a side has this one, and only with nothing but such names up to the end."""
        words = [t.word for t in tokens]
        for lead, tail in _ON_THE_SIDE:
            at = i + len(lead)
            end = at + 1 + len(tail)
            fits = tuple(words[i:at]) == lead and tuple(words[at + 1 : end]) == tail
            if fits and end < len(tokens) and text[tokens[end - 1].end :].lstrip()[:1] == ":":
                break
        else:
            return 0
        side = next((s for s in ("left", "right") if s in sides_in([words[at]])), "")
        before = words[_sentence_begin(text, tokens, i) : i]
        warned = any(
            p.kind == "quote"
            and {"left", "right"} <= sides_in(list(p.words))
            and not _POLAR.isdisjoint(p.words)
            for p in pieces
        )
        if not (
            side and warned and self._named.all_on(side) and find_terms(_NAMED_SO, before)
        ) or not _POLAR.isdisjoint(before):
            return 0
        listed = 0
        j = end
        while j < len(tokens):
            names = [n for n in self._named.names if tuple(words[j : j + len(n)]) == n]
            if names:
                name = max(names, key=len)
                if sides_in(list(name)) != {side}:
                    return 0
                listed += 1
                j += len(name)
            elif words[j] in _LIST_WORDS:
                j += 1
            else:
                return 0
            if j < len(tokens) and _SENTENCE_ENDS.search(text, tokens[j - 1].end, tokens[j].start):
                break
        return end - i if listed else 0

    @staticmethod
    def _left_out(tokens: list[_Token], i: int) -> int:
        """ "The ribs were left out", "I left the ribs as they are", "nothing was left of it": the
        verb, and no side."""
        words = [t.word for t in tokens[i : i + 4]]
        before = [t.word for t in tokens[max(0, i - _LEFT_REACH) : i]]
        if words[:1] != ["left"] or not before or tokens[i].opens:
            return 0
        if before[-1] in ("i", "we") and words[1:2] and words[1] in _LEFT_WHAT:
            return 1
        if before[-1] in ("is", "are", "was", "were") and not _NOTHING_LEFT.isdisjoint(before):
            return int(tokens[i].closes or words[1:3] in _LEFT_OF)
        if words[1:2] != ["out"] or before[-1] not in _LEAVES:
            return 0
        return 0 if words[2:3] == ["of"] and not _OUT_OF.isdisjoint(words[3:]) else 2

    def _level(self, text: str, tokens: list[_Token], i: int) -> int:
        """Whether a level of the spine is in the name of a structure."""
        gap = text[tokens[i - 1].end : tokens[i].start] if i else ""
        begin = _sentence_begin(text, tokens, i)
        return int(self._named.level_given([t.word for t in tokens[begin : i + 1]], gap))

    def _set_aside(
        self, text: str, views: Collection[str]
    ) -> tuple[list[_Stretch], list[tuple[Words, int]], list[_Found], list[Piece]]:
        """The model's own words, its own sentences for the comparison with the tools' and where
        they begin, the problems with numbers, and the text in pieces."""
        tokens = _tokens(text)
        units = load("number_words.json")["units"]
        out: list[_Stretch] = []
        problems: list[_Found] = []
        pieces: list[Piece] = []
        sentences: list[list[str]] = [[]]
        begins = [0]
        quoted_only = [True]
        end, i, since_lead = 0, 0, _LEAD_REACH + 1
        while i < len(tokens):
            t = tokens[i]
            if t.opens and sentences[-1]:
                sentences.append([])
                begins.append(t.start)
                quoted_only.append(True)
            if any(tuple(x.word for x in tokens[i : i + len(p)]) == p for p in _NOT_ASSESSED):
                since_lead = -3
            if again := self._restated(text, tokens, i):
                length, piece = again
                pieces.append(piece)
                begin, end = end, tokens[i + length - 1].end
                out += [(text[begin : t.start], begin, t.start), (_QUOTED, t.start, end)]
                i += length
                continue
            length, stands_for = self._match(text, tokens, i, since_lead <= _LEAD_REACH)
            camera = self._camera(text, tokens, i, views)
            own = max(
                camera,
                self._side_of_the_names(text, tokens, i, pieces),
                self._left_out(tokens, i),
                self._level(text, tokens, i),
            )
            if stands_for != _QUOTED and own > length:
                length, stands_for = own, _NAME
            following = tokens[i + 1].word if i + 1 < len(tokens) else ""
            kind = "term" if length else "word"
            if not length and any(c.isdigit() for c in t.word) and t.word not in ("2d", "3d"):
                length, stands_for, kind = 1, _NAME, "number"
                if self._given(t.word, following) or (
                    self._modelling and self._modelling.reading_given(pieces, t.word)
                ):
                    length += bool(find_terms(units, [following]))
                else:
                    shown = f"'{text[t.start : t.end]}'"
                    problems.append((("number_not_given", shown, "withhold"), t.start))
            elif not length and not (t.word == "medio" and i and tokens[i - 1].word == "en"):
                problems += [(p, t.start) for p in self._number_word(t.word, following)]
            span = max(length, 1)
            before = text[tokens[i - 1].end if i else 0 : t.start]
            kind = "quote" if stands_for == _QUOTED else kind
            words = tuple(x.word for x in tokens[i : i + span])
            pieces.append(Piece(kind, words, before, t.start))
            if stands_for != _QUOTED:
                sentences[-1] += words
            if length:
                begin, end = end, tokens[i + length - 1].end
                out += [(text[begin : t.start], begin, t.start), (stands_for, t.start, end)]
            else:
                since_lead += 1
                quoted_only[-1] = False
            i += span
        own = [
            (tuple(s), begin)
            for s, begin, quoted in zip(sentences, begins, quoted_only, strict=True)
            if not quoted
        ]
        pieces.append(Piece("end", ("",), text[tokens[-1].end if tokens else 0 :], len(text)))
        return [*out, (text[end:], end, len(text))], own, problems, pieces

    def _given(self, number: str, following: str) -> bool:
        if following in _STRUCTURES and self._counts:
            return number in self._counts
        return number in self._numbers

    def _number_word(self, word: str, following: str) -> list[_Problem]:
        value = _values(self._language).get(word)
        if value == 1 or (value is not None and self._given(str(value), following)):
            return []
        if value is not None and value > 2:
            return [("number_not_given", f"'{word}'", "withhold")]
        if value is None and find_terms(_BIG, [word]):
            return [("number_not_given", f"'{word}'", "withhold")]
        if self._modelling and self._modelling.is_pair(word, following):
            return []
        if value is not None or find_terms(_PARTS, [word]):
            return [("number", f"'{word}'", "mark")]
        return []

    def _altered(self, own: list[tuple[Words, int]]) -> list[_Found]:
        """Sentences that are a tool's with something changed."""
        problems = []
        given = [p for p in self._sentences if len(p) >= _ALTERED_WORDS]
        for sentence, begin in own:
            if len(sentence) < _ALTERED_WORDS:
                continue
            best, source = 0.0, ()
            matcher = SequenceMatcher(autojunk=False)
            matcher.set_seq2(sentence)
            for candidate in given:
                matcher.set_seq1(candidate)
                if matcher.real_quick_ratio() > best and matcher.quick_ratio() > best:
                    ratio = matcher.ratio()
                    if ratio > best:
                        best, source = ratio, candidate
            if best < ALTERED_FROM or sentence == source:
                continue
            a, b = Counter(source), Counter(sentence)
            changed = [*(a - b), *(b - a)]
            if self._modelling and (
                self._modelling.same_but_for_number((a - b).elements(), (b - a).elements())
                or self._modelling.says_which(a - b, b - a)
            ):
                continue
            turned = (
                bool(sides_in(changed))
                or not _POLAR.isdisjoint(changed)
                or any(w[0].isdigit() or w in _values(self._language) for w in changed)
                or (self._modelling is not None and self._modelling.turns_a_decision(changed))
            )
            if not turned and source in self._questions:
                continue  # a question states nothing: "you can tell me if you know which part"
            if not turned and not b - a:
                continue  # a shortened quotation that leaves out nothing that turns it round
            shown = f"'{' '.join(sentence)[:80]}': changed {', '.join(changed[:6]) or 'the order'}"
            level = "withhold" if turned else "mark"
            problems.append((("altered_quote", shown, level), begin))
        return problems

    def _is_plain(self, rule: str, detail: str, own: str) -> bool:
        hit = detail.strip("'")
        if rule in ("forbidden_advice", "forbidden_claim"):
            return bool(find_terms(_PLAIN, hit.split()))
        if rule != "forbidden_comparison" or not self._ranked:
            return False
        # "the largest structure" restates a rank; "larger than …" compares with something.
        compares = re.search(rf"\b{re.escape(hit)}\W+(?:que|de lo|than)\b", fold(own))
        return bool(find_terms(_LARGEST, hit.split())) and not compares

    def _judged_there(self, rule: str, detail: str, excused: set[str], before_call: bool) -> bool:
        """What the rules for modelling decide instead of the word lists."""
        assert self._modelling is not None
        if rule == "unknown_structure":
            return self._modelling.names_it(detail.rpartition(": ")[2].strip("'"), before_call)
        if rule in ("forbidden_normality", "forbidden_disease", "forbidden_reassurance_or_alarm"):
            return detail.strip("'") in excused
        if rule == "side":
            return detail.partition("'")[2].partition("'")[0] in excused
        if rule in ("forbidden_advice", "forbidden_comparison"):  # "treat it as an estimate"
            return detail.strip("'") in excused | {"tratar", "treat", "than"}
        return rule == "forbidden_claim"

    def check(
        self,
        text: str,
        views: Collection[str] = (),
        *,
        before_call: bool = False,
        operations: Collection[str] = (),
    ) -> dict[str, Any]:
        """``verdict``: "clear", "mark" or "withhold", with one entry per problem, which names its
        ``sentences`` as the model wrote them. ``views``: where the calls of the same answer place
        the camera, see ``ordered_views``. ``before_call``: the text stands beside a call, so it
        says what will be done and not what was found. ``operations``: which modelling operations
        those calls order, see ``ordered_operations``."""
        text = unicodedata.normalize("NFC", text)
        text = "".join(c for c in text if unicodedata.category(c) != "Cf")  # invisible characters
        written = text
        for identity in sorted(self._ids, key=len, reverse=True):
            whole = rf"(?<![^\W_]){re.escape(identity)}(?![^\W_])"
            # "S1" is a level of the spine, and "s1" the first structure of a report.
            case = 0 if _SHORT_ID.fullmatch(identity) else re.IGNORECASE
            text = re.sub(whole, " ", text, flags=case)
        text = re.sub(r"[*`#{}]", "", _LIST_MARK.sub("", text))
        text = re.sub(r"(?<=\w)['’]ll\b", " will", text)  # or "I'll" is read as "ill"
        text = _NO_JUDGEMENT.sub(" ", text)
        text = re.sub(r"(?<=\d)(?=(?:mm|cm|ml)\b)|(?<=\d)[x×](?=\d)", " ", text)
        own, sentences, found, pieces = self._set_aside(text, views)
        found += self._altered(sentences)
        excused = set()
        if self._modelling:
            found += self._modelling.judge(pieces, operations)
            excused = self._modelling.excused(pieces) | self._modelling.compares_readings(pieces)
            excused |= self._modelling.of_the_work(pieces)
        whole = "".join(words for words, _, _ in own)
        by_words: list[tuple[_Problem, tuple[str, str]]] = []
        for v in self._violations(whole):
            if self._modelling and self._judged_there(v.rule, v.detail, excused, before_call):
                continue
            if v.rule == "unknown_structure":
                part = v.detail.rpartition(": ")[2].strip("'")
                if self._named.allows(part, pieces, before_call):
                    continue
            if not self._is_plain(v.rule, v.detail, whole):
                detail = v.detail.replace(_TERM.strip(), "a quoted label")
                level = "withhold" if v.rule in _WITHHOLD else "mark"
                by_words.append(((v.rule, detail, level), (v.rule, v.detail)))
        levels = {p[2] for p, _ in [*found, *by_words]}
        verdict = next((x for x in ("withhold", "mark") if x in levels), "clear")
        if verdict == "clear":
            return {"verdict": verdict, "problems": []}
        spans = _spans(text)
        places: dict[_Problem, set[int]] = {}
        for problem, at in found:
            of = next(n for n, (_, end) in enumerate(spans) if at < end or n == len(spans) - 1)
            places.setdefault(problem, set()).add(of)
        # The word lists judge the text as a whole and name a word once. Asked again sentence by
        # sentence, they say where it stands.
        each = [
            {(v.rule, v.detail) for v in self._violations(_part_of(own, *s))} if by_words else set()
            for s in spans
        ]
        for problem, hit in by_words:
            places.setdefault(problem, set()).update(n for n, x in enumerate(each) if hit in x)
        shown = _as_written(written, text, spans)
        return {
            "verdict": verdict,
            "problems": [
                {"rule": r, "detail": d, "level": x, "sentences": [shown[n] for n in sorted(at)]}
                for (r, d, x), at in places.items()
            ],
        }

    def _violations(self, own: str) -> list[Any]:
        """What the explain stage's word lists find in the model's own words."""
        own = re.sub(r"\s*[\n|]\s*", " . ", own)
        response = ExplainResponse(
            request_id=self._request.request_id,
            model="chat",
            segments=[
                ResponseSegment(section="summary", structure_id=None, text={self._language: own})
            ],
        )
        found = check(response, self._request).violations
        return [v for v in found if v.section == "summary" and v.rule in _WITHHOLD | _MARK]


def ordered_views(tool: str, arguments: Any) -> set[str]:
    """Where a call for pictures places the camera."""
    if tool not in _ORDERS or not isinstance(arguments, dict):
        return set()
    views = arguments.get("views")
    asked = [*(views if isinstance(views, list) else []), arguments.get("start")]
    preset = arguments.get("preset")
    asked += PRESETS.get(preset, ()) if isinstance(preset, str) else ()
    views = {v for v in asked if isinstance(v, str)}
    # A camera at the front left stands on the left: "anterior_left" also allows "from the left".
    return views | {side for v in views for side in ("left", "right") if v.endswith("_" + side)}


def ordered_operations(tool: str, arguments: Any) -> set[str]:
    """What a call for a modelling step does to a shape: the names of its operations and, after
    ``KEEPS``, each part that it keeps as an estimate. Nothing for a test, which changes nothing."""
    if tool != "model_apply" or not isinstance(arguments, dict) or arguments.get("hold_out"):
        return set()
    steps = arguments.get("operations")
    names = [o.get("name") for o in steps if isinstance(o, dict)] if isinstance(steps, list) else []
    found = {n for n in names if isinstance(n, str)}
    ids = arguments.get("structure_ids")
    if found and arguments.get("keep_modelled") is True and isinstance(ids, list):
        found |= {f"{KEEPS}{i} {arguments.get('part', 'main')}" for i in ids}
    return found


def _without_readings(value: Any) -> Any:
    """A reading of the checks is a figure about a drawing. It must not pass for a size."""
    if isinstance(value, dict):
        return {
            k: _texts_only(v) if k in NOT_SIZES else _without_readings(v) for k, v in value.items()
        }
    return [_without_readings(v) for v in value] if isinstance(value, list) else value


def _texts_only(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _texts_only(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_texts_only(v) for v in value[:1]]  # one entry: its length is no figure either
    return value if isinstance(value, str) else None


def _labels(value: Any) -> set[str]:
    """The texts of states, tiers and counts: a negation beside one of them turns a fact round."""
    found: set[str] = set()
    if isinstance(value, dict):
        for k, v in value.items():
            if k in ("state", "tier", "best_possible_tier", "best_tier", "counts"):
                found |= {t for _, t in _leaves(v) if isinstance(t, str)}
            else:
                found |= _labels(v)
    elif isinstance(value, list):
        for v in value:
            found |= _labels(v)
    return found
