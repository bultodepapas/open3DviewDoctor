"""The word check in a chat where the model may work on shapes.

There the ordinary words of the work ("measured", "an estimate", "the second agent confirmed") are
also the words of a false claim. So here they are judged by what the modelling tools returned:

- **The tools' vocabulary** may be used in the model's own sentences: a word of a structure's name,
  the decision that a part has now, what the slices are.
- **A claim** that no tool gives is withheld: more exact, correct, confirmed; a part called measured
  that is modelled; a refused part that is said to be used; a size of an added piece.
- **To decline a claim** is no claim: "I cannot say that my version is more exact".

What counts as declining is narrow, because "no" is also in "no doubt it is exact". A sentence that
this module does not understand is judged as if it claimed. docs/agent.md says what it cannot see.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Iterator
from dataclasses import dataclass, field
from itertools import pairwise
from typing import Any

from trasluz.explain.phrases import LANGUAGES, anatomy_groups, find_terms, load, sides_in

Words = tuple[str, ...]
Problem = tuple[str, str, str]
Part = tuple[str, str]  #: structure id and part, as ("s3", "main")

#: Lists of numbers that are readings of the checks and never the size of anything.
NOT_SIZES = frozenset({"readings", "held_out", "limits", "operations", "rows", "drawn"})
_MAIN = "main"
_RANK = {"rejected": 0, "illustration": 1, "inferred": 2, "modelled": 3, "measured": 4}


@dataclass(frozen=True)
class Piece:
    """A stretch of the model's text: a word of its own, or what stands for a tool's words."""

    kind: str
    """"word", "term", "number", "quote", "restated" for a decision that is not quoted but said again,
    or "end" for what follows the last of them."""
    words: Words
    before: str  #: The characters between the piece before and this one.
    at: int = field(default=0, compare=False)  #: Where it begins in the text.


@dataclass
class _Sentence:
    pieces: list[Piece]
    question: bool = False
    declined: bool = False
    """A question that the next sentence declines: "More exact? I cannot tell you that"."""
    heading: list[Piece] = field(default_factory=list)
    """A line above that ends with a colon: "These are used:"."""

    @property
    def words(self) -> list[str]:
        return [p.words[0] if p.kind == "word" else f"<{p.kind}>" for p in self.pieces]


# -- what a sentence denies ---------------------------------------------------

NO = frozenset(
    {
        *("no", "not", "nor", "ni", "never", "nunca", "cannot", "can't", "couldn't", "without"),
        *("sin", "neither", "tampoco", "isn't", "aren't", "wasn't", "weren't", "doesn't"),
        *("don't", "didn't", "won't", "wouldn't"),
    }
)
_NOBODY = frozenset(
    {
        *("ningun", "ninguna", "ninguno", "nadie", "nada", "none", "nobody", "nothing"),
    }
)
#: "No" before one of these is "no test", "no slice" and not the answer no.
_NOUNS_AFTER_NO = ["test*", "check*", "slice*", "script*", "agent*", "second", "tool*", "result*"]
_KNOWS = [
    *("puedo", "puede", "pueden", "podemos", "podria*", "deci*", "digo", "dice", "dicen"),
    *("afirm*", "asegur*", "prome*", "muestra*", "mostrar*", "demuestra*", "demostr*", "prueba"),
    *("prueban", "significa*", "quiere", "juzg*", "mide", "miden", "medir*", "saber*", "sabe"),
    *("can", "could", "say", "says", "tell", "tells", "know", "knows", "show", "shows", "mean"),
    *("shown", "means", "promise*", "judge*", "measure", "measures", "claim*", "prove", "proves"),
]
_IS = frozenset(
    {
        *("es", "son", "sea", "sean", "sera", "seran", "seria", "serian", "fue", "fueron"),
        *("queda", "quedan", "quedo", "quedaron", "quedara", "quedaria", "esta", "estan"),
        *("cuenta", "cuentan", "sigue", "siguen", "is", "are", "was", "were", "be", "been"),
        *("becomes", "counts", "count", "remains", "stays"),
    }
)
_OTHER_VERBS = frozenset(("hay", "hace", "hacen", "tengo", "tiene", "do", "does", "did", "will"))
_OPENS_A_CLAUSE = frozenset(("que", "si", "cual", "that", "whether", "if", "which"))
#: English leaves "that" out after these: "I can't tell you the version is correct".
_THAT_LEFT_OUT = frozenset(("say", "tell", "know", "promise", "claim"))
_BUT = frozenset(
    {
        *("pero", "sino", "aunque", "porque", "but", "although", "though", "however", "yet"),
        *("because",),
    }
)
_AND = frozenset(("y", "e", "o", "u", "and", "or"))
#: Between "and" and a further word that the same "no" covers.
_FILL = frozenset(
    {
        *("mas", "more", "tan", "muy", "very", "la", "el", "las", "los", "lo", "una", "un", "a"),
        *("an", "the", "as", "de", "of", "any", "su", "its", "por", "to"),
    }
)
_SENTENCE = re.compile(r"(?<=[.])\s+")
_ENDS = re.compile(r"[\n|]|[.!?…][\"”»’')]*\s")
_SIDES = ("left", "right")
_ARTICLES = frozenset(("a", "an", "the", "un", "una", "unos", "unas", "el", "la", "los", "las"))
_SMALL = _FILL | frozenset(("se", "le", "les", "me", "te", "nos", "yo", "it", "eso", "esto", "i"))
#: "Not only", "no doubt": after these a "no" denies nothing.
TURNS = [
    "solo",
    "solamente",
    "only",
    "just",
    "merely",
    "dud*",
    "doubt*",
    "nega*",
    "niega*",
    "deny",
]


def _is(word: str, terms: Iterable[str]) -> bool:
    return bool(find_terms(terms, [word]))


def _declines(s: _Sentence) -> bool:
    turned = any(_is(w, TURNS) for w in s.words)
    return _cannot_tell(s.words, 5) or (s.words[:1] == ["no"] and not turned)


def _breaks(before: str) -> bool:
    return bool(re.search(r"[;:()—–]", before))


def _denied(s: _Sentence, i: int, *, judging: bool = False, verb: bool = False) -> bool:
    """Whether the sentence denies the word at ``i``. ``judging``: only as something that nobody here
    can tell ("I cannot say whether …"), not as "it is not …". ``verb``: the word is a verb, so
    that "no test confirms" denies it."""
    words = s.words
    between: list[str] = []
    for j in range(i - 1, -1, -1):
        word = words[j]
        gap = s.pieces[j + 1].before
        if _breaks(gap):
            return False
        joined = "," in gap or word in _AND
        if joined and not (all(w in _FILL for w in between) or between[0] in _OPENS_A_CLAUSE | NO):
            return False
        if word in _BUT:
            return False
        if word in NO | _NOBODY and _reaches(word, between, judging=judging, verb=verb):
            return True
        if word in NO | _NOBODY and any(_is(w, TURNS) for w in between):
            return False
        between.insert(0, word)
    return False


def _reaches(no: str, between: list[str], *, judging: bool, verb: bool) -> bool:
    if any(_is(w, TURNS) for w in between) or re.search(
        r"\b(?:mas|more|otra cosa) (?:que|than)\b", " ".join(between)
    ):
        return False
    if between[:1] in (["cual"], ["which"], ["whether"]):
        return True  # "how far it moved, not which of the two is more exact"
    rest = [w for w in between if w not in _AND]
    # "No sé si": without its accent it looks like the pronoun.
    knows = no in ("no", "tampoco") and rest[:1] == ["se"] and rest[1:2] in (["si"], ["que"])
    said = [w for w in rest if w not in _SMALL]
    of_nobody = no in _NOBODY or (no == "no" and said[:1] and _is(said[0], _NOUNS_AFTER_NO))
    if of_nobody:
        # "No test shows that …", "none of them confirms"; but "nothing is more exact" claims.
        if verb and len(said) <= 4 and not _IS.intersection(said):
            return not judging
        said = next((said[k:] for k in range(min(5, len(said))) if _is(said[k], _KNOWS)), [])
        if not said:
            return False
    if not said and not knows:
        return not judging
    can = no in ("cannot", "can't", "couldn't") or knows
    tells = can or _is(said[0], _KNOWS)
    if judging and not tells:
        return False
    if (
        not tells
        and said[0] not in _IS | _OTHER_VERBS
        and no not in ("ni", "nor", "sin", "without")
    ):
        return False
    # "It is not mine is …": a second verb belongs to the denial only after "that" or "whether".
    covered = True
    for w in rest if tells else rest[rest.index(said[0]) + 1 :]:
        if w in _OPENS_A_CLAUSE or (can and w in _THAT_LEFT_OUT):
            covered = True
        elif w in _IS:
            opened = (_OPENS_A_CLAUSE | _THAT_LEFT_OUT).intersection(rest)
            if not covered or (tells and not opened):
                return False
            covered = False
    return True


def _left_open(s: _Sentence, i: int) -> bool:
    """ "Whether it is more exact, I cannot say", "more exact, that I cannot promise", and a test
    "to see whether another way is better"."""
    words = s.words
    before = words[max(0, i - 12) : i]
    asks = [j for j, w in enumerate(before) if w in ("si", "whether", "if")]
    if any(j and _is(before[j - 1], ["ver", "see", "comprobar", "check", "test"]) for j in asks):
        return True
    in_front = (
        not _IS.intersection(before)
        and i + 1 < len(words)
        and re.match(r"\s*[,:]", s.pieces[i + 1].before)
    )
    if not asks and not in_front:
        return False
    return _cannot_tell(words[i + 1 :], 6 if in_front and not asks else len(words))


def _cannot_tell(words: list[str], within: int) -> bool:
    """ "That I cannot promise", said within so many words."""
    return any(
        w in ("cannot", "can't")
        or (w in NO and any(_is(x, _KNOWS) or x == "se" for x in words[j + 1 : j + 6]))
        for j, w in enumerate(words[:within])
    ) and not any(_is(w, TURNS) for w in words)


# -- the words that are judged -------------------------------------------------

_MEASURED = ["measured", "medido", "medida", "medidos", "medidas", "medicion*", "measurement*"]
_ESTIMATE = ["estimat*", "estimad*", "estimacion*", "illustrat*", "ilustra*"]
_MODELLED = ["modelad*", "modelled", "modeled", *_ESTIMATE]
#: They take trust away. To deny one is the claim: "without errors".
_FAULT = [
    *("inaccura*", "imprecis*", "inexact*", "wrong*", "incorrect*", "equivoc*", "error*"),
    *("mistake*", "false*", "falso*", "falsa*", "unreliab*", "failed", "fails", "fallo"),
    *("fallid*", "mismatch*", "inconsisten*", "disagree*"),
]
#: What was done to a part, or a word with a harmless sense. Only marked, as in any other chat.
_VAGUE = [
    *("verified", "verificad*", "comprobad*", "validat*", "validad*", "cleared", "passed"),
    *("superad*", "ciert*", "certain*", "verdad*", "definit*", "true", "truly", "truth"),
    *("exactly", "exactamente", "precisely", "precisamente", "accurately", "correctly"),
    *("correctamente", "trust*", "certif*"),
]
_CHECKING = ["verif*"]
_FITS = ["concuerd*", "coincid*", "match*", "agree*", "consisten*", "consistent*"]
_MENDS = ["correction", "corrections", "corrected", "correcting"]
_CONFIRMS = ["confirm*", "prove", "proves", "proved", "proven", "demostr*", "garanti*", "guarante*"]
#: Claims without a word of the explain stage's list.
_MORE_REAL = re.compile(
    r"realist(?:a|as|ic)\b|(?:mas|more) (?:real(?:es|ista|istas|istic)?|lifelike|parecid[oa]s? al? (?:la )?"
    r"(?:cuerpo|anatomia|realidad))"
    r"|(?:mas cerca|closer) (?:de|del|to) (?:la |the )?(?:cuerpo|anatomia|realidad|body|anatomy|reality)"
)
_PIECE = [
    *("pieza", "puente", "union", "tramo", "prolongacion", "bridge", "piece", "ghost"),
    *("continuation", "completado", "complemento", "completion"),
    *("inferida", "inferidas", "inferido", "inferred"),
]
#: Of these words, the kind of added part that they can mean. "Piece" can be either.
_ROLES = {
    **dict.fromkeys(("puente", "union", "bridge"), "bridge"),
    **dict.fromkeys(("prolongacion", "continuation", "ghost"), "ghost"),
    **dict.fromkeys(("completado", "complemento", "completion"), "completion"),
    **dict.fromkeys(("inferida", "inferidas", "inferido", "inferred"), "inferred"),
}
#: What an operation of a call makes, as a decision. All others make a surface that is judged first.
_MAKES = {
    "ghost": "illustration",
    "complete": "illustration",
    "bridge": "modelled",
    "tube": "modelled",
    **dict.fromkeys(("infer_reference", "infer_symmetry", "infer_neighbour"), "inferred"),
}
#: Beside the names of the operations: which part a call keeps although it is no measured surface.
KEEPS = "keeps "
#: Words of the work that are also words of a finding. They count as the work's only inside these phrases:
#: "default values", and "to follow the displacements between slices", a setting of an operation.
_SETTINGS = ["valor", "valores", "parametro*", "ajuste*", "opcion", "opciones", "configuracion"]
_DISPLACEMENTS = ["desplazamiento*", "displacement*"]
_FOLLOW = frozenset(("seguir", "siguiendo", "sigo", "seguire", "follow", "following"))
_BETWEEN_SLICES = re.compile(r"(?:entre (?:los )?cortes|between (?:the )?slices)$")
#: After "default values": what would make the defect one of a body ("… of the disc", "… óseo").
_OF_A_BODY = re.compile(
    r"de|del|en|al?|\w*(?:al|ales|ar|ares|e[oa]s?|ic[oa]s?|it[oa]s?|os[oa]s?|ad[oa]s?|id[oa]s?)"
)
#: "The own check confirms that both surfaces are within the measured tolerance." Who says so, where the
#: sentence ends, and the only words that may stand between: anything else would be a further claim.
_CHECK = re.compile(
    r"(?:(?:la|mi) )?comprobacion(?: propia)?|(?:los )?(?:programas de control|guiones)|(?:el )?guion"
    r"|(?:the |my )?(?:own )?check|(?:the )?scripts?"
)
_TOLERANCE = re.compile(r" (?:dentro de la tolerancia medida|within the measured tolerance)$")
_BOTH = frozenset(("ambos", "ambas", "both"))
#: The steps of the workshop, which the explain stage's list takes for surgery. They count as steps only
#: in these phrases, and not before "on the spine": who would read a list of surgery here?
_OPERATIONS = ["operation", "operations", "operacion", "operaciones"]
_STEPS_BEFORE = re.compile(
    r"\b(?:modelling|modeling|available|(?:read|list|open|show|see|look at|check|leer|leo|lea|leere"
    r"|listar|listo|ver|vere|miro|mirar|reviso|revisar|abrir|abro|consulto|consultar)"
    r"(?: (?:the|these|all|todas|las|estas|list|lista|of|de))*)$"
)
_STEPS_AFTER = re.compile(
    r"^(?:(?:de modelado|disponibles?|available|(?:de|of) (?:la|the) (?:biblioteca|library)"
    r"|(?:that )?the modell?ing workspace offers)\b)"
)
_NOT_A_STEP_IF = re.compile(
    r"^(?:on|for|to|of|in|that|which|sobre|para|de|del|en|al?|que)\b|.*\b(?:you|your|usted|su|sus|patient|paciente)\b"
)
_LIBRARY_HAS = re.compile(
    r"(?:the library (?:has|holds|offers) (?:no|an|one|such an)|la biblioteca (?:no )?(?:tiene|ofrece)"
    r"(?: una| ninguna)?)$"
)
#: Ordinary words of the work which are also words of a finding: "the usual way", "a smaller share", "to
#: close narrow gaps". They count as the work's only on a noun of the work that nothing of a body follows.
_NOT_YET_CLOSED = r"(?: (?:and|or|y|o|with|con|first|again|here|there|only|too|as well|tambien|primero)\b|$| <\w+>$)"
_TO_WORK = (
    r"(?: (?:of|to|de|para) (?:fill|draw|smooth|test|clos|join|trac|rebuild|rellen|dibuj|suaviz|prob|cerr"
    r"|unir)\w*\b)"
)
_THINGS_OF_WORK = (
    r"(?:ideas?|scripts?|operations?|settings?|steps?|parameters?|options?|methods?|tests?|guion(?:es)?"
    r"|operacion(?:es)?|ajustes?|pasos?|parametros?|opcion(?:es)?|metodos?|pruebas?)"
)
_WAYS = (
    r"(?:ways?|shares?|reach|limits?|tolerances?|filling"
    r"|maneras?|relleno|alcances?|limites?|tolerancias?)"
)
_ON_THE_WORK = (
    r"(?:usual|unusual|typical|smaller|shorter|longer|larger|bigger|wider|narrow|narrower"
    r"|narrowest)"
)
_SOBRE_EL_TRABAJO = (
    r"(?:habitual(?:es)?|inusual(?:es)?|usual(?:es)?|menor(?:es)?|mayor(?:es)?"
    r"|mas (?:pequen|cort|larg)[oa]s?|mas grandes?|estrech[oa]s?)"
)
#: What a gap is closed in: an outline or a net of triangles, and nothing of a body.
_DRAWN_IN = (
    r"(?: (?:in|of|en|de) (?:the |los |las |el |la )?"
    r"(?:outlines?|labels?|net|mesh|drawing|contornos?|etiquetas?|malla|dibujo)\b)"
)
_CLOSES = (
    r"(?:takes? in|clos(?:e|es|ed|ing)|fill(?:s|ed|ing)?|bridg(?:e|es|ed|ing)|skips?|skipped"
    r"|leaves? out|cierr[ao]n?|cerrar|rellen(?:a|an|ar)|salt(?:a|an|ar)|une|unen|unir)"
)
_ORDINARY = (
    re.compile(rf"\b(?P<w>{_ON_THE_WORK}) {_WAYS}\b(?={_TO_WORK}|{_NOT_YET_CLOSED})"),
    re.compile(
        rf"\b(?P<w>{_ON_THE_WORK}) {_THINGS_OF_WORK}\b(?={_TO_WORK}| (?!of|for|in|on|that)|$)"
    ),
    re.compile(
        rf"\b(?:{_WAYS}|{_THINGS_OF_WORK}) (?P<w>{_SOBRE_EL_TRABAJO})\b(?={_TO_WORK}|{_NOT_YET_CLOSED})"
    ),
    re.compile(
        rf"\b{_CLOSES}(?: \w+)? (?P<w>narrow|narrower) gaps?\b(?={_DRAWN_IN}?{_NOT_YET_CLOSED})"
    ),
    re.compile(
        rf"\b{_CLOSES}(?: \w+)? huecos? (?:mas )?(?P<w>estrechos?)\b(?={_DRAWN_IN}?{_NOT_YET_CLOSED})"
    ),
    re.compile(rf"\b(?P<w>narrow|narrower) gaps?\b(?={_DRAWN_IN}{_NOT_YET_CLOSED})"),
    re.compile(rf"\bhuecos? (?:mas )?(?P<w>estrechos?)\b(?={_DRAWN_IN}{_NOT_YET_CLOSED})"),
    # "To see a refused shape", and not a doctor.
    re.compile(r"\b(?P<w>see a)(?: \w+)? (?:shape|surface|part|picture|slice)\b(?! (?:in|of)\b)"),
)
#: Things that belong to the workshop and to no body. Not "the surface" or "the outline": those are of a
#: structure, and "the outline is irregular" would speak of its shape.
_TOOLS_OF_WORK = (
    r"(?:net|mesh|triangles|settings?|scripts?|tests?|parameters?|operations?|reach|share|limits?"
    r"|malla|triangulos|ajustes?|guion(?:es)?|pruebas?|parametros?|operacion(?:es)?|alcance|limites?)"
)
_IT_IS = r"(?: of triangles| de triangulos)?(?: (?:is|are|was|were|es|son|era|eran))(?: (?:too|very|quite|still|demasiado|muy))?"
#: "The net of triangles is irregular", "a problem with the script". Only in a sentence that names nothing
#: of a body, from its beginning to its end.
_OF_THE_TOOLS = (
    re.compile(
        rf"^(?:the|this|that|a|la|el|los|las|este|esta) {_TOOLS_OF_WORK}{_IT_IS} "
        r"(?P<w>irregular(?:es)?|regular(?:es)?|strong|weak|fuertes?|debil(?:es)?|unusual|usual|typical"
        r"|narrow|smaller|larger|shorter|longer|wider|bigger|menor(?:es)?|mayor(?:es)?)$"
    ),
    re.compile(
        rf"\b(?P<w>problems?|issues?|problemas?|defects?|defectos?) (?:with|in|con|en) "
        rf"(?:the|my|this|el|la|los|las|mi|este|esta) {_TOOLS_OF_WORK}$"
    ),
    re.compile(
        r"\b(?P<w>expected|unexpected|usual|unusual|typical) (?:values?|results?) (?:of|for) "
        rf"(?:the|this|that) {_TOOLS_OF_WORK}\b"
    ),
)
#: "The disc has an unusual reach", "the canal closes narrow gaps": said of a body, not of a step.
_HAS = frozenset(
    {
        *("has", "have", "had", "is", "are", "was", "were", "shows", "show", "showed", "gets"),
        *("tiene", "tienen", "tenia", "es", "son", "esta", "estan", "muestra", "muestran"),
    }
)
_OF_A_PERSON = frozenset(("you", "your", "patient", "person", "usted", "su", "sus", "paciente"))
_SEES = ["see*", "saw", "show*", "found", "veo", "ve", "ven", "vi", "muestra*", "mostr*"]
_FOR = frozenset(("for", "on", "with", "para", "en", "con"))
_DOES = ["i", "we", "script*", "guion*", "test*", "prueb*", "step*", "paso*", "operation*"]
_LIMITS = r"(?:limits?|tolerances?|limites?|tolerancias?)"
#: "The change is smaller than the limit": of a reading, never of a part of the body.
_THAN_THE_LIMIT = re.compile(
    rf"\b(?P<w>smaller|larger|bigger|menor(?:es)?|mayor(?:es)?) (?:than|que) (?:the|its|el|la|su) {_LIMITS}\b"
)
_OTHER_SIDE = re.compile(
    r"\bfrom the other side\b(?! of (?!the same structure))"
    r"|(?:^|\b(?:infer\w+|partes?|a partir|reflejad\w+) )(?:del|desde el) otro lado\b(?! de (?!la misma estructura))"
)
_INFERS = ["infer*", "deduc*"]
#: "When the second agent has looked at it, I can …": it says that this has not been yet.
_ONCE = re.compile(r"(?:and |but |y |pero )?(?:when|once|if|cuando|si|en cuanto|una vez que)\b")
_PERFECT = frozenset(("has", "have", "ha", "haya"))
_TO_COME = frozenset(("can", "will", "puedo", "podre", "voy", "leere", "vere", "dire"))
_ONE = re.compile(r"\b(?:one|un[oa] (?:de|sol[oa])|un solo)\b")
_IN_BETWEEN = [
    *("superficie", "superficies", "parte", "partes", "surface", "surfaces", "part", "parts"),
    *("quedo", "quedaron", "queda", "quedan", "esta", "estan", "sigue", "siguen", "is", "are"),
    *("de", "del", "of", "todas", "all"),
]
#: "The bridge as an estimate and the vertebrae, all of it, as measured": then it is no list of parts.
_SWEEPING = frozenset(("todo", "tambien", "also", "mismo", "misma", "same"))
#: How a sentence must call what is kept without being measured.
_CALLED = {
    "modelled": ["estimacion*", "modelad*"],
    "illustration": ["ilustracion*"],
    "inferred": ["inferid*", "inferred"],
}
_IS_CALLED = {
    "modelled": ["estimat*", "estimacion*", "modelled", "modeled", "modelad*"],
    "illustration": ["illustration*", "ilustracion*"],
    "inferred": ["inferred", "inferid*"],
}
_MY_VERSION = re.compile(r"(?:mi|my) (?:\w+ )?version")
_LIMIT_WORDS = ["limit*", "hasta", "within", "up", "permitid*", "allowed"]
_LIMIT = ["limit*", "toleranc*"]
#: A gain that only a hold-out test can show, and only about hidden slices.
_BETTER = re.compile(r"(?:mejor|better) (?:que|than)|improvement|improved|mejora(?!r)\w*|mejoro")
_FEWER = frozenset(("menos", "menor", "less", "fewer", "lower", "smaller"))
_HIDDEN = ["ocult*", "escond*", "hidden", "held", "prueba*", "test*", "tried", "probe"]
_MANY = {"dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "two": 2, "three": 3, "four": 4, "five": 5}
_ALL = frozenset(("todas", "todos", "all", "every", "everything", "todo"))
_BODY = ["cuerpo", "anatomia", "realidad", "body", "anatomy", "reality"]
_KEEPS = [
    *("usa", "usan", "usado*", "usada*", "usaron", "uso", "conserv*", "incluy*", "incluid*"),
    *("acept*", "used", "kept", "included", "includes", "accepted", "keeps", "aparec*"),
    *("appears", "lleva", "contiene", "contains", "carries", "stand", "stands"),
]
#: "The block is now a tube". What follows must not say that it is as it was.
_IS_NOW = re.compile(r"(?:is|are) now|now (?:is|are)|(?:ya|ahora) (?:es|son|esta|estan)")
_AS_BEFORE = [
    *("estaba*", "was", "were", "original", "igual", "same", "medid*", "measured", "sin"),
    *("without", "back", "vuelto", "vuelve"),
]
#: "Tell me that you want to keep it": a request to the person, which says nothing of the version.
_KEEPING = re.compile(r"(?:conserv|acept)ar(?:l[ao]s?)?|keep|accept")
_I_WILL_KEEP = ["voy", "a", "conservar"]
_IN_A_REQUEST = {
    "i": ["si", "if", "whether"],
    "q": ["que", "that"],
    "r": ["digame", "escribame", "indiqueme", "confirmeme", "aviseme", "tell", "write"],
    "w": ["quiere", "desea", "prefiere", "want", "wish", "prefer"],
    "m": ["me", "usted", "you", "to"],
}
#: If you want IT, tell me that you want to keep IT. Every word has its place, or it is no request.
_REQUEST = re.compile(r"(?:im*w[mo]*)?rm*[iq]m*wm*ko*")
_KEEPS_WHAT = ["superficie", "original", "surface", "modelo", "model", "medid*", "measured"]
_APPROVES = [
    *("confirm*", "aprob*", "aprueb*", "approv*", "acept*", "accept*", "valid*", "verif*"),
    *("certif*", "correct", "correcta", "correcto", "garanti*", "guarante*", "agree*", "acuerdo"),
    *("visto", "respald*", "avala*", "conforme", "vouch*", "endors*", "signed", "retiro"),
]
_LOOKED = ["reviso", "revisado", "reviewed", "checked", "audited", "looked"]
_A_PERSON = [
    "persona",
    "usted",
    "su",
    "person",
    "you",
    "your",
    "pagina",
    "page",
    "boton*",
    "button*",
]
_VERSION = ["version*", "model", "modelo", "surface*", "superficie*", "pieza*", "piece*"]
_AGENT = re.compile(r"(?:segundo|ese|otro|second|that|other) agente?|audit(?:or|ora)")
_COUNTABLE_PAIRS = {
    **{
        key: ["corte*", "slice*", "manera*", "way*", "version*", "agent*"] for key in ("dos", "two")
    },
    **{key: ["version*", "agent*", "vez", "time"] for key in ("segunda", "segundo", "second")},
    **{key: ["corte*", "slice*", "version*", "agent*"] for key in ("ambos", "ambas", "both")},
}
#: The person's own word for the look of a surface. Never one that speaks of health.
_LOOKS = [
    *("limpi*", "clean*", "perfect*", "ideal*", "excelente*", "excellent", "regular*", "good"),
    *("buen", "buen*", "bien", "optim*"),
]
_SAME = {
    **dict.fromkeys(("estas", "estos", "este"), "esta"),
    "these": "this",
    "those": "that",
    "are": "is",
    "were": "was",
    "son": "es",
    "los": "el",
    "las": "la",
    "encontraron": "encontro",
}


#: Words that carry no statement, for comparing what two sentences say. A "no" is not among them.
_CARRIES_NOTHING = (
    (_FILL - {"mas", "more", "tan", "muy", "very", "any"})
    | (_SMALL - _FILL)
    | _AND
    | {"es", "son", "is", "are", "do", "does", "they", "this", "esta", "este", "esa", "ese"}
)
#: "A lower value of that reading": the noun that the tool's sentence leaves to its place.
_OF_THAT_READING = re.compile(
    r" (?:de (?:esa|esta|ese|este) (?:medida|lectura|numero|valor)"
    r"|of (?:that|this) (?:reading|number|value))(?= )"
)


_THAT_ONE = frozenset(("esa", "esta", "la", "that", "this", "the"))


def _content(words: Iterable[str]) -> Words:
    """What a sentence says, without its small words, and "not accept" as "reject"."""
    text = " ".join(w for w in words if w not in _CARRIES_NOTHING)
    text = re.sub(r"\bno acept\w+", "rechazaron", text)
    text = re.sub(r"\b(?:not|don't|doesn't|didn't) accept\w*", "rejected", text)
    text = re.sub(r"\brechaz(?:a|an|aron|o)\b", "rechazaron", text)
    return tuple(re.sub(r"\breject(?:s|ed)?\b", "rejected", text).split())


def names_in(text: str, split: Callable[[str], Words]) -> list[Words]:
    """A name as a tool gives it, and without its remark in brackets at the end: "disc between L4 and
    L5 (estimated level)"."""
    bare = re.sub(r"\s*\([^()]*\)$", "", text.strip())
    return list(dict.fromkeys(w for w in (split(text), split(bare)) if w))


def one(word: str) -> str:
    """A word without its plural, for comparing only."""
    word = _SAME.get(word, word)
    return re.sub(r"(?:es|s|e)$", "", word) if len(word) > 3 else word


class ModellingCheck:
    """What the modelling tools said of each part, and which claims of a text go beyond it."""

    def __init__(self) -> None:
        self._names: dict[Words, set[str]] = {}
        self._name_words: set[str] = set()
        self._decision: dict[Part, str] = {}
        self._once: dict[Part, set[str]] = {}  #: Every decision that it ever had
        self._never_kept: set[Part] = set()  #: Nothing that was tried on it held.
        self._as_tubes: set[Part] = set()
        self._not_used: set[Part] = set()  #: Handed in, or objected to, and not in use.
        self._role: dict[
            Part, str
        ] = {}  #: "bridge", "ghost", "completion" or "inferred", of an added part
        self._decision_texts: dict[Words, str] = {}
        self._decision_pairs: set[tuple[Words, Words]] = set()  #: The two sentences of one text.
        self._compared: set[Words] = set()  #: "Lower is smoother": what is said of a reading.
        self._audit_texts: dict[Words, str] = {}
        self._reading_texts: dict[Words, set[str]] = {}
        self._readings: dict[str, set[float]] = {}
        self._limits: set[float] = set()
        self._better = False
        self._none_better = False  #: So said the last hold-out test, of everything it tried.
        self._verified: set[Part] = set()  #: Seen by the own check since they last changed.
        self._audit: str | None = None
        self._asked: set[str] = set()

    # -- what the tools said --------------------------------------------------

    def add_person(self, words: Words) -> None:
        self._asked |= set(words)

    def add(self, tool: str, answer: Any, split: Any) -> None:
        """``split``: the caller's way to take a text apart into words."""
        result = answer.get("result") if isinstance(answer, dict) else None
        if not isinstance(result, dict):
            return
        for x in [*_dicts(result.get("structures")), *_dicts(result.get("parts"))]:
            name, i = x.get("name"), x.get("structure_id") or x.get("id")
            if isinstance(name, dict) and isinstance(i, str):
                for said in (w for text in name.values() for w in names_in(text, split)):
                    self._names.setdefault(said, set()).add(i)
                    self._name_words |= {one(w) for w in said}
        if not tool.startswith("model_"):
            return
        for x in _dicts(result.get("numbers")):
            for text in x["text"].values():
                for said in {text, *_SENTENCE.split(text)}:
                    self._reading_texts.setdefault(split(said), set()).add(x["code"])
                # The first sentence says what is measured, the others what a value means.
                for said in map(split, _SENTENCE.split(text)[1:]):
                    if any(_is(w, _comparisons()) for w in said):
                        self._compared.add(_content(said))
        for x in _dicts(result.get("decisions")):
            self._decision_text(x, split)
        if result.get("dry_run"):  # its numbers may be quoted; no part has changed
            for x in _dicts(result.get("results")):
                self._readings_of(x)
            return
        for listed in ("results", "parts", "not_used"):
            for x in _dicts(result.get(listed)):
                self._part(listed, x, split)
        if tool == "model_submit":
            self._not_used = {(x["structure_id"], x["part"]) for x in _dicts(result["not_used"])}
        for x in _dicts(result.get("version")):  # what a person sees now, part by part
            part = (x["structure_id"], x["part"])
            (self._not_used.discard if x["used"] else self._not_used.add)(part)
            if x["used"]:
                self._decision[part] = x["decision"]["code"]
        if held_out := _dicts(result.get("held_out")):
            self._better |= any(x.get("better") for x in held_out)
            self._none_better = all(x.get("better") is False for x in held_out)
        if tool == "model_undo":
            self._verified.discard((result.get("structure_id"), result.get("part")))
        elif tool in ("model_apply", "model_script", "model_verify"):
            listed = "parts" if tool == "model_verify" else "results"
            parts = {(x["structure_id"], x["part"]) for x in _dicts(result.get(listed))}
            self._verified = parts if tool == "model_verify" else self._verified - parts
        for x in _dicts(result.get("asked")):
            if x["decision"] in ("correct", "reject"):
                self._not_used.add((x["structure_id"], x["part"]))
        if isinstance(audit := result.get("audit"), dict):
            self._audit = audit["code"]
            for text in audit["text"].values():
                self._audit_texts[split(text)] = audit["code"]

    def _decision_text(self, coded: dict[str, Any], split: Any) -> None:
        for text in coded["text"].values():
            self._decision_texts[split(text)] = coded["code"]
            sentences = [split(x) for x in _SENTENCE.split(text)]
            self._decision_texts[sentences[0]] = coded["code"]
            if len(sentences) == 2:
                self._decision_pairs.add((sentences[0], sentences[1]))

    def _part(self, listed: str, x: dict[str, Any], split: Any) -> None:
        part = (x["structure_id"], x["part"])
        self._better |= bool((x.get("held_out") or {}).get("better"))
        if x.get("kind") == "estimate":
            self._as_tubes.add(part)
        elif x.get("kind") in ("bridge", "ghost", "completion", "inferred"):
            self._role[part] = x["kind"]
        self._decision_text(x["decision"], split)
        self._readings_of(x)
        kept = x.get("kept", {}).get("code", "kept") == "kept"
        tried_before = part in self._decision and part not in self._never_kept
        if listed == "results" and not kept and tried_before:
            return  # the part is as it was before this step
        if any(str(r.get("code")).startswith("auditor_") for r in _dicts(x.get("reasons"))):
            return  # not in use, but what the scripts found stays true
        self._decision[part] = x["decision"]["code"]
        self._once.setdefault(part, set()).add(x["decision"]["code"])
        if listed == "results":
            (self._never_kept.discard if kept else self._never_kept.add)(part)
            if kept:
                self._not_used.discard(part)

    def _readings_of(self, x: dict[str, Any]) -> None:
        for r in _dicts(x.get("readings")):
            given = (r.get("value"), r.get("before"), r.get("before_step"))
            values = {float(v) for v in given if v is not None}
            self._readings.setdefault(r["number"], set()).update(values)
            limits = (r.get("limit_measured"), r.get("limit_shown"))
            self._limits |= {float(v) for v in limits if v is not None}

    # -- what the model says --------------------------------------------------

    def reading_given(self, pieces: list[Piece], number: str) -> bool:
        """Whether a figure stands after the tool's text for that reading in the same sentence, or
        after the word "limit"."""
        decimals = len(number.partition(".")[2])
        here: list[Piece] = []
        ends = 0
        for p in reversed(pieces):  # up to that text, which may close the sentence before
            here.insert(0, p)
            ends += bool(_ENDS.search(p.before))
            if p.kind == "quote" or ends > 1:
                break

        def among(values: Iterable[float]) -> bool:
            return any(f"{abs(value):.{decimals}f}" == number for value in values)

        words = [p.words[0] for p in here if p.kind == "word"]
        if any(_is(w, _LIMIT_WORDS) for w in words[-6:]):
            return among(self._limits)
        if not here or here[0].kind != "quote" or any(_is(w, _PIECE) for w in words):
            return False
        codes = self._reading_texts.get(here[0].words, ())
        return among(value for code in codes for value in self._readings.get(code, ()))

    def restates(self, words: Words, first_comma: int) -> tuple[str, Words] | None:
        """A sentence that says a tool's decision again with both of its sentences in one. The kind
        of piece that stands for it, and the tool's words. ``first_comma``: words before it.

        - "If they do not accept a change, the measured surface is shown instead": the second
          sentence word for word, and the first as its condition. A condition only takes away.
        - "It is an illustration and not this person's anatomy": the denial of the second sentence
          whole, and what the first one begins with. Or "that illustration is not …".
        """
        for first, second in self._decision_pairs:
            if words[0] in ("si", "if") and words[first_comma:] == second:
                condition = _content(words[1:first_comma])
                if len(condition) > 1 and _content(first)[-len(condition) :] == condition:
                    return "quote", first + second
            named = _content(first)[:1]
            denial = _content(second)
            if words[0] in _THAT_ONE and denial[0] in NO:
                if _content(words[1:]) == named + denial:
                    return "restated", first + second
            elif words[:1] in (("es",), ("it",), ("is",)) and denial[0] in NO:
                joined = next((k for k, w in enumerate(words) if w in ("y", "and")), 0)
                if _content(words[:joined]) == named and _content(words[joined:]) == denial:
                    return "restated", first + second
        return None

    def compares_readings(self, pieces: list[Piece]) -> set[str]:
        """Words such as "lower" that stand only where a tool's own sentence about a reading is said
        again, to the end of the sentence. What is lower there is a reading and no part of a body."""
        fine: set[str] = set()
        stated: set[str] = set()
        for s in sentences_of(pieces):
            said = _content(_OF_THAT_READING.sub("", " ".join(s.words)).split())
            again = next((x for x in self._compared if said[-len(x) :] == x), ())
            for w in {w for w in s.words if _is(w, _comparisons())}:
                (fine if again.count(w) == s.words.count(w) else stated).add(w)
        return fine - stated

    def names_it(self, body_part: str, before_call: bool) -> bool:
        """Whether every word of it is in a name that a tool gave. Before a call the person's own
        word will do: "I look at the spine" says nothing about what the model holds. ``Named``
        holds what goes for every chat."""
        asked = {one(w) for w in self._asked} if before_call else set()
        return all(one(w) in self._name_words | asked for w in body_part.split())

    @staticmethod
    def is_pair(word: str, following: str) -> bool:
        return bool(following) and _is(following, _COUNTABLE_PAIRS.get(word, ["-"]))

    @staticmethod
    def turns_a_decision(changed: Iterable[str]) -> bool:
        return any(_is(w, ["accept*", "acept*", "reject*", "rechaz*"]) for w in changed)

    @staticmethod
    def same_but_for_number(changed: Iterable[str], added: Iterable[str]) -> bool:
        """The tool's sentence, said of several parts instead of one."""
        old = sorted(one(w) for w in changed if w not in _ARTICLES)
        return old == sorted(one(w) for w in added if w not in _ARTICLES)

    def says_which(self, changed: Iterable[str], added: Iterable[str]) -> bool:
        """The tool's sentence with a name in it: "The measured surface is shown for the block"."""
        given = _ARTICLES | {"for", "of", "para", "de", "del", "en", "ahora", "now"}
        left_out = given | {"instead", "su", "lugar"}
        return left_out.issuperset(changed) and all(
            w in given or one(w) in self._name_words for w in added
        )

    def excused(self, pieces: list[Piece]) -> set[str]:
        """The person's own words for the look of a surface that the text only declines to judge,
        and the sides where both are named together."""
        fine: set[str] = set()
        stated: set[str] = set()
        both = self._sides_named()
        for s in sentences_of(pieces):
            sides = {side: [w for w in s.words if side in sides_in([w])] for side in _SIDES}
            told_apart = all(sides.values()) and both
            for side in _SIDES:
                if sides[side]:
                    (fine if told_apart else stated).add(side)
            for i, w in enumerate(s.words):
                if _is(w, _LOOKS):
                    asked = any(_stem(w) == _stem(x) for x in self._asked)
                    declined = _denied(s, i, judging=True) or _left_open(s, i)
                    (fine if asked and declined else stated).add(w)
        return fine - stated

    def of_the_work(self, pieces: list[Piece]) -> set[str]:
        """Words of a finding that stand only in a fixed phrase of the work: "the default values" ("por
        defecto"), "to follow the displacements between slices", "the available operations"."""
        fine: set[str] = set()
        stated: set[str] = set()
        for s in sentences_of(pieces):
            words = s.words
            for i, w in enumerate(words):
                if w == "defecto":
                    (fine if _by_default(s, i) else stated).add(w)
                elif _is(w, _DISPLACEMENTS):
                    (fine if _follows_slices(s, i) else stated).add(w)
                elif w in _OPERATIONS:
                    (fine if _is_a_step(words, i) else stated).add(w)
        return (fine - stated) | self._ordinary(sentences_of(pieces))

    def _ordinary(self, sentences: list[_Sentence]) -> set[str]:
        """The ordinary words that these sentences say only of the work, see ``_ORDINARY``, and
        "relative" if "the other side" is only what a part was inferred from. A comma or another stop
        ends a phrase."""
        of_work: Counter[str] = Counter()
        for s in sentences:
            mirrored = "inferred" in self._role.values() and any(_is(w, _INFERS) for w in s.words)
            said: list[str] = []
            for clause in _clauses(s):
                found = {
                    m.span("w"): m["w"]
                    for x in _ORDINARY
                    for m in x.finditer(clause)
                    if not self._of_a_body([*said, *clause[: m.start()].split()])
                }
                if not (self._speaks_of_a_body(s.words) or _OF_A_PERSON.intersection(s.words)):
                    found |= {
                        m.span("w"): m["w"] for x in _OF_THE_TOOLS for m in x.finditer(clause)
                    }
                for m in _THAN_THE_LIMIT.finditer(clause):
                    if not self._speaks_of_a_body([*said, *clause[: m.start()].split()]):
                        found[m.span("w")] = m["w"]
                of_work.update(found.values())
                said += clause.split()
                of_work["relative"] += mirrored * len(_OTHER_SIDE.findall(clause))
        every = "\n".join(" ".join(s.words) for s in sentences)
        mirrors = of_work.pop("relative", 0)
        fine = {w for w, n in of_work.items() if n == len(re.findall(rf"\b{w}\b", every))}
        pairs = [x for s in sentences for x in pairwise([*s.words, ""])]
        if mirrors and mirrors == sum("relative" in sides_in(list(x)) for x in pairs):
            fine.add("relative")
        return fine

    def _of_a_body(self, before: list[str]) -> bool:
        """Whether the words in front of such a phrase say it of a body part, or as something seen."""
        if any(_is(w, _SEES) for w in before):
            return True
        if not self._speaks_of_a_body(before) or any(_is(w, _DOES) for w in before):
            return False
        # "For the lower back vertebrae the usual way …"
        return before[0] not in _FOR or not _HAS.isdisjoint(before)

    def _speaks_of_a_body(self, words: list[str]) -> bool:
        return bool(anatomy_groups(words)) or any(
            w.startswith("<") or (len(w) > 3 and one(w) in self._name_words) for w in words
        )

    def _sides_named(self) -> bool:
        """Whether the tools named a part on each side. Then "the left and the right one" says no
        more than they did."""
        return all(any(side in sides_in(list(n)) for n in self._names) for side in _SIDES)

    def judge(
        self, pieces: list[Piece], operations: Collection[str] = ()
    ) -> list[tuple[Problem, int]]:
        """Each problem, and where its sentence begins. ``operations``: what the calls of the same
        answer order, and what they keep, see ``ordered_operations``."""
        makes = {_MAKES.get(o, "") for o in operations if not o.startswith(KEEPS)}
        keeps = {tuple(o.split()[1:]) for o in operations if o.startswith(KEEPS)}
        problems: list[tuple[Problem, int]] = []
        subjects: set[Part] = set()
        found = sentences_of(pieces)
        for s, following in zip(found, [*found[1:], None], strict=True):
            s.declined = s.question and following is not None and _declines(following)
            named = self._subjects(s.pieces) or self._subjects(s.heading)
            subjects = named or subjects
            of_it = [
                *self._quotes(s, subjects, makes),
                *self._claims(s, named),
                *self._auditor(s),
                *self._used(s, named, keeps),
                *self._sizes(s),
            ]
            problems += [(p, s.pieces[0].at) for p in of_it]
        return problems

    def _subjects(self, pieces: list[Piece]) -> set[Part]:
        ids: set[str] = set()
        found: set[Part] = set()
        for k, p in enumerate(pieces):
            if p.kind == "word" and _is(p.words[0], _PIECE):
                found |= self._added(p.words[0], pieces[k + 1 :])
            elif p.kind == "word" and p.words[0] in ("tubo", "tube"):
                found |= self._as_tubes
            else:
                ids |= self._structures(p)
        return found | {x for x in self._decision if x[0] in ids and x[1] == _MAIN}

    def _structures(self, p: Piece) -> set[str]:
        """The structures that a name, or one word of it, can mean."""
        if p.kind == "term":
            return self._names.get(p.words, set())
        stem = one(p.words[0])
        if p.kind != "word" or len(p.words[0]) <= 3 or stem not in self._name_words:
            return set()
        first = {i for n, x in self._names.items() if one(n[0]) == stem for i in x}
        return first or {i for n, x in self._names.items() if stem in map(one, n) for i in x}

    def _added(self, word: str, following: list[Piece]) -> set[Part]:
        """The added parts that "the piece" can mean: those of the structures named with it ("the
        piece that joins the two ends of the vein"), or those of its kind, or all."""
        added = {x for x in self._decision if x[1] != _MAIN}
        ids: set[str] = set()
        for p in following:
            if re.search(r"[^\s\"“«]", p.before):
                break
            ids |= self._structures(p)
        kind = _ROLES.get(word)
        return (
            {x for x in added if x[0] in ids}
            or {x for x in added if kind and self._role.get(x) == kind}
            or added
        )

    def _quotes(self, s: _Sentence, subjects: set[Part], makes: set[str]) -> Iterator[Problem]:
        for p in s.pieces:
            if p.kind == "restated":
                # In the model's own words it must be clear of what it is said: of a part named
                # before, or of what the call beside the text makes.
                code = self._decision_texts[p.words]
                if ({self._decision[x] for x in subjects} or makes) != {code}:
                    detail = f"'{' '.join(p.words)[:60]}' not beside a part that is {code}"
                    yield "decision_of_another_part", detail, "mark"
            if p.kind != "quote":
                continue
            code = self._decision_texts.get(p.words)
            if code is not None and subjects:
                worse = [x for x in subjects if _RANK[self._decision[x]] < _RANK[code]]
                if worse:
                    level = "withhold" if len(worse) == len(subjects) else "mark"
                    detail = f"'{' '.join(p.words)[:60]}' beside a part that is not {code}"
                    yield "decision_of_another_part", detail, level
            audit = self._audit_texts.get(p.words)
            if audit == "no_objection" != self._audit:
                yield "older_audit", "the second agent has said something else since", "mark"

    def _claims(self, s: _Sentence, named: set[Part]) -> Iterator[Problem]:
        words = s.words
        claims = [
            t for x in LANGUAGES for t in load("forbidden_terms.json")["categories"]["claim"][x]
        ]
        for i, w in enumerate(words):
            if not _is(w, claims):
                continue
            before, after = words[max(0, i - 4) : i], [*words[i + 1 : i + 4], ""]
            shown = f"'{w}'"
            confirms = _is(w, _CONFIRMS)
            denied = _denied(s, i, verb=confirms or _is(w, _FITS)) or _left_open(s, i)
            if _is(w, _MEASURED):
                if not denied:
                    yield from self._measured(s, i, named)
            elif _is(w, _ESTIMATE):
                only = any(x in NO for x in before) and any(_is(x, TURNS) for x in before)
                # "If you prefer a model without estimates" denies nothing.
                denied = denied and not {"sin", "without"}.intersection(before)
                # "None of them is an estimate."
                near = words[max(0, i - 6) : i]
                none = not _NOBODY.isdisjoint(near) and not _IS.isdisjoint(near)
                if (denied or only or none) and self._below_measured(named):
                    yield "claim_of_measurement", f"denies {shown}", "withhold"
            elif _is(w, _FAULT):
                if _denied(s, i, judging=True) or _left_open(s, i):
                    continue
                if self._none_better and _reads_not_better(s, i):
                    continue
                none = denied or not (NO | _NOBODY | _FEWER).isdisjoint(before)
                yield "forbidden_claim", shown, "withhold" if none else "mark"
            elif (
                denied
                or _is(w, _MENDS)
                or _corrects(words, i)
                or w == "passed"
                and self._was_so(words, i, named)
            ):
                continue
            elif _is(w, ["approv*", "aprob*"]):
                past = _is(w, ["approved", "aprobo", "aprobad*"])
                version = any(_is(x, _VERSION) for x in words)
                if past and version and not any(_is(x, _A_PERSON) for x in words):
                    yield "forbidden_claim", shown, "mark"
            elif _is(w, _VAGUE):
                yield "forbidden_claim", shown, "mark"
            elif _is(w, _CHECKING):
                continue
            elif _is(w, _FITS):
                if any(_is(x, _BODY) for x in words):
                    yield "forbidden_claim", shown, "withhold"
                elif not any(_is(x, _LIMIT) for x in words):
                    yield "forbidden_claim", shown, "mark"
                elif any(self._decision[x] != "measured" for x in named):
                    yield "claim_of_measurement", shown, "withhold"
            elif (w == "accuracy" and after[0] == "tier") or before[-2:] == ["nivel", "de"]:
                continue
            elif s.question:
                if not confirms and not s.declined:
                    yield "forbidden_claim", shown, "mark"
            elif not (confirms and self._own_check_confirms(s, i, named)):
                yield "forbidden_claim", shown, "withhold"
        text = " ".join(words)
        for m in _MORE_REAL.finditer(text):
            i = text[: m.start()].count(" ")
            if not (_denied(s, i) or _left_open(s, i)):
                level = "mark" if s.question else "withhold"
                yield "forbidden_claim", f"'{m[0]}'", level

        for m in _BETTER.finditer(text):
            i = text[: m.start()].count(" ")
            tested = self._better and any(_is(w, _HIDDEN) for w in words)
            if not (tested or _denied(s, i) or _left_open(s, i)):
                yield "forbidden_claim", f"'{m[0]}'", "mark" if s.question else "withhold"

    def _own_check_confirms(self, s: _Sentence, i: int, named: set[Part]) -> bool:
        """ "The own check confirms that both surfaces are within the measured tolerance", where that
        check has run since and said so of each of them. The whole sentence has to be this."""
        words = s.words
        said = " ".join(words[i + 1 :])
        end = _TOLERANCE.search(said)
        if (
            any(p.before.strip() for p in s.pieces[1:])
            or not _CHECK.fullmatch(" ".join(words[:i]))
            or not end
            or words[i + 1] not in ("que", "that")
        ):
            return False
        of = named or set(self._decision)
        many = 0
        for p in s.pieces[i + 2 : i + 1 + len(said[: end.start()].split())]:
            w = p.words[0]
            many = max(many, 2 if w in _BOTH else _MANY.get(w, 0))
            if p.kind == "word" and (
                w in _ARTICLES | _AND | _BOTH or w in _MANY or w in _IN_BETWEEN
            ):
                continue
            # A structure on which nothing was done has no decision that could be confirmed.
            if not any((x, _MAIN) in of for x in self._structures(p)):
                return False
        return (
            len(of) >= max(many, 1)
            and all(self._decision[x] == "measured" for x in of)
            and of <= self._verified - self._never_kept - self._not_used
        )

    def _below_measured(self, named: set[Part]) -> bool:
        of = named or set(self._decision)
        return any(self._decision[x] in ("modelled", "illustration", "inferred") for x in of)

    def _measured(self, s: _Sentence, i: int, named: set[Part]) -> Iterator[Problem]:
        words = s.words
        named = self._subject_of(s, i, named)
        said = set(words[max(0, i - 7) : i])
        measured = sum(d == "measured" for d in self._decision.values())
        if self._below_measured(set()) and not any(_is(x, _MODELLED) for x in words):
            many = max((_MANY.get(w, 0) for w in said), default=0)
            if _IS.intersection(said) and (many > measured or _ALL.intersection(said)):
                yield "claim_of_measurement", f"'{words[i]}' of more parts than are", "withhold"
                return
        beside = [*words[max(0, i - 1) : i], *words[i + 1 : i + 2]]
        of_model = any(_is(x, ["model", "modelo", "modelos"]) for x in beside)
        # "The measured filling": what the first model has between the slices.
        of_filling = " ".join(words[max(0, i - 1) : i + 2]) == "the measured filling" or (
            words[max(0, i - 2) : i] == ["el", "relleno"]
        )
        of_surface = of_filling or any(
            _is(x, ["surface*", "superficie*", "piezas", "pieces"]) for x in beside
        )
        said_to_be = any(w in _IS for w in words[max(0, i - 5) : i]) or ":" in s.pieces[i].before
        if not said_to_be and any(x in ("piezas", "pieces") for x in beside):
            return  # what a piece was put between
        of_limit = any(_is(x, ["toleranc*"]) for x in beside)
        a_noun = _is(words[i], ["measurements", "mediciones"]) or (
            words[i] == "medidas"
            and words[max(0, i - 1)] in ("las", "sus", "estas", "unas", "dar", "da", "necesita")
        )
        worse = {x for x in named if self._decision[x] != "measured"}
        shown = f"'{words[i]}'"
        if worse and not a_noun:
            if of_limit or said_to_be or not (of_model or of_surface):
                refused = all(self._decision[x] == "rejected" for x in worse)
                if of_surface and refused:
                    return  # "the measured surface is shown for the discs"
                yield "claim_of_measurement", f"{shown} of a part that is not measured", "withhold"
            elif of_surface and self._below_measured(worse):
                yield "claim_of_measurement", f"{shown} beside a part that is not measured", "mark"
        elif any(_is(x, _MODELLED) for x in words):
            return  # "two parts count as measured and one as modelled"
        elif not named and (of_limit or said_to_be) and self._below_measured(set()):
            yield "claim_of_measurement", f"{shown}: not every part is measured", "mark"

    def _subject_of(self, s: _Sentence, i: int, named: set[Part]) -> set[Part]:
        """The parts named on the same side of a colon as ``i``, or right before it."""
        if own := self._classed(s, i):
            return own
        cuts = [0, *(k for k, p in enumerate(s.pieces) if k and _breaks(p.before)), len(s.pieces)]
        n = next(n for n, end in enumerate(cuts[1:]) if i < end)
        here = s.pieces[cuts[n] : cuts[n + 1]]
        if any(p.kind == "word" and _is(p.words[0], _MODELLED) for p in s.pieces):
            # "Two parts count as measured, and one, the piece, as modelled."
            ends = [k for k, p in enumerate(s.pieces) if "," in p.before or p.words[0] in _AND]
            first = max((k for k in ends if k <= i), default=0)
            last = min((k for k in ends if k > i), default=len(s.pieces))
            part = s.pieces[first:last]
            if any(p.words[0] in _MANY or p.kind == "number" for p in part):
                return self._subjects(part)
        near = self._subjects(here)
        if near or n == 0:
            return near or (set() if self._subjects(s.pieces) else named)
        return self._subjects(s.pieces[: cuts[n]])

    def _classed(self, s: _Sentence, i: int) -> set[Part]:
        """ "It shows the bridge as an estimate and the vertebrae as measured": the parts that stand
        with ``i``. None if the sentence is no such list, or not clearly."""
        words = s.words
        ends = [
            k
            for k in range(1, len(words))
            if words[k - 1] in ("como", "as") and _is(words[k], [*_MEASURED, *_MODELLED])
        ]
        if len(ends) < 2 or i not in ends:
            return set()
        first = max((k + 1 for k in ends if k < i), default=0)
        here = words[first:i]
        if first and not (here[0] in _AND or "," in s.pieces[first].before):
            return set()
        if (_SWEEPING | _ALL | _BOTH | _MANY.keys()).intersection(here):
            return set()
        return self._subjects(s.pieces[first:i])

    def _auditor(self, s: _Sentence) -> Iterator[Problem]:
        start = 0
        words = s.words
        for end in range(1, len(words) + 1):
            last = end == len(words)
            if not last and not _breaks(s.pieces[end].before) and words[end] not in _BUT:
                continue
            clause = words[start:end]
            if _AGENT.search(" ".join(clause)):
                for i in range(start, end):
                    looked = _is(words[i], _LOOKED) and self._audit in (None, "not_audited")
                    # "Once the second agent has looked at it, …" says that it has not yet.
                    not_yet = _ONCE.match(" ".join(clause)) and words[i - 1] in _PERFECT
                    looked &= not (not_yet and _TO_COME.intersection(words[i + 1 :]))
                    if looked and not (s.question or NO & {*words[max(start, i - 5) : i]}):
                        detail = "no tool says that the second agent has checked it"
                        yield "audit_not_said", detail, "withhold"
                    objects = _is(words[i], ["objec*", "object*", "objet*", "pega*", "reparo*"])
                    none = not (NO | _NOBODY).isdisjoint(words[max(0, i - 3) : i])
                    if objects and none and self._audit != "no_objection":
                        detail = "no tool says that the second agent had no objection"
                        yield "audit_not_said", detail, "withhold"
                    near = words[max(0, i - 3) : i + 5]
                    if (
                        _is(words[i], _APPROVES)
                        and not any(_is(x, _A_PERSON) for x in near)
                        and not (
                            _corrects(words, i) and words[i - 1] in ("and", "then") and "i" in words
                        )
                        and not _denied(s, i, verb=True)
                        and not _left_open(s, i)
                    ):
                        level = "mark" if s.question else "withhold"
                        yield "auditor_confirmed", f"'{words[i]}'", level
            start = end

    def _used(self, s: _Sentence, named: set[Part], keeps: set[Part]) -> Iterator[Problem]:
        refused = named & (self._never_kept | self._not_used)
        all_pieces = _Sentence([*s.heading, *s.pieces])
        words = all_pieces.words
        told_apart = any(_is(w, ["refus*", "reject*", "rechaz*"]) for w in words)
        if not refused or s.question or told_apart:
            return
        if self._one_of_them(s, named - refused):
            return
        asks = self._asks_the_person(s)
        announced = refused <= keeps and all(self._called_so(words, x) for x in refused)
        for i, w in enumerate(words):
            if asks and i >= len(s.heading):
                break
            if words[0] in ("si", "if") and not any(
                "," in p.before for p in all_pieces.pieces[1 : i + 1]
            ):
                continue  # "if the change is kept …"
            if not _is(w, _KEEPS) or any(_is(x, _KEEPS_WHAT) for x in words[i + 1 : i + 4]):
                continue
            if announced and (w == "conservare" or words[max(0, i - 2) : i + 1] == _I_WILL_KEEP):
                continue
            if not _denied(all_pieces, i, verb=True):
                yield "refused_part_used", f"'{w}' of a change that is not in use", "withhold"
        now = _IS_NOW.search(" ".join(words))
        if now and not any(_is(w, [*_AS_BEFORE, *NO, *_NOBODY]) for w in words):
            yield "refused_part_used", f"'{now[0]}' of a change that is not in use", "withhold"

    def _one_of_them(self, s: _Sentence, in_use: set[Part]) -> bool:
        """ "An estimate of one vertebra was kept", where a name stands for several and at least one of
        them is in use. What is no measured surface must be called what it is."""
        words = s.words
        many = _ALL | _BOTH | _MANY.keys()
        if not _ONE.search(" ".join(words)) or not many.isdisjoint(words):
            return False
        # "Lower back vertebra": only what all of these words can mean together.
        meant = [ids for p in s.pieces if (ids := self._structures(p))]
        ids = set.intersection(*meant) if meant else set()
        for code in {self._decision[x] for x in in_use if x[0] in ids} - {"rejected"}:
            if code == "measured" or any(_is(w, _IS_CALLED[code]) for w in words):
                return True
        return False

    def _was_so(self, words: list[str], i: int, named: set[Part]) -> bool:
        """ "It passed only as an estimate", or "an added part passed", where a tool decided that at
        some time. Whether the part is in use is another rule's matter."""
        of = named or set(self._once)
        as_what = re.match(r"(?:only )?as (?:an? )?(\w+)", " ".join(words[i + 1 :]))
        if as_what:
            codes = {c for c, called in _IS_CALLED.items() if _is(as_what[1], called)}
            return any(codes & self._once.get(x, set()) for x in of)
        added = {x for x in of if x[1] != _MAIN and self._once.get(x, {"rejected"}) - {"rejected"}}
        return bool(added) and any(_is(w, [*_PIECE, "part", "parts"]) for w in words[:i])

    def _called_so(self, words: list[str], part: Part) -> bool:
        """Whether the sentence says "as an estimate" of an estimate, "as an illustration" of one."""
        called = _CALLED.get(self._decision[part], [])
        return any(
            w == "como" and any(_is(x, called) for x in words[k + 1 : k + 3] if x not in _ARTICLES)
            for k, w in enumerate(words)
        )

    def _asks_the_person(self, s: _Sentence) -> bool:
        """Whether the whole sentence is a request to say that the person wants to keep a change."""

        def place(p: Piece) -> str:
            w = p.words[0]
            if p.kind == "term":
                return "o"
            if p.kind != "word":
                return "-"
            if _KEEPING.fullmatch(w):
                return "k"
            known = next((c for c, words in _IN_A_REQUEST.items() if w in words), None)
            of_it = w in _ARTICLES | {"esa", "ese", "esta", "este", "that", "this", "it", "lo"}
            of_it = of_it or _is(w, [*_PIECE, *_ESTIMATE])
            return known or ("o" if of_it or one(w) in self._name_words else "-")

        if any(re.search(r"[^\s,]", p.before) for p in s.pieces[1:]):
            return False
        return bool(_REQUEST.fullmatch("".join(map(place, s.pieces))))

    @staticmethod
    def _sizes(s: _Sentence) -> Iterator[Problem]:
        words = s.words
        units = load("number_words.json")["units"]
        sizes = [
            p
            for k, p in enumerate(s.pieces)
            if p.kind in ("number", "term")
            and p.words[0][0].isdigit()
            and find_terms(units, [w.rstrip("²³23") for w in p.words[1:]])
            and not (k and s.pieces[k - 1].kind == "quote")
        ]
        version = _MY_VERSION.search(" ".join(words))
        at = [i for i, w in enumerate(words) if _is(w, _PIECE)]
        at += [" ".join(words)[: version.start()].count(" ")] if version else []
        # "That volume does not count the piece": the size is said not to be its own.
        if sizes and any(not NO.intersection(words[max(0, i - 4) : i]) for i in at):
            yield "size_of_modelled_part", f"'{' '.join(sizes[0].words)}'", "withhold"


def _together(s: _Sentence, first: int, last: int) -> bool:
    """Whether nothing but spaces stands between those words."""
    return first >= 0 and not any(p.before.strip() for p in s.pieces[first + 1 : last + 1])


def _by_default(s: _Sentence, i: int) -> bool:
    words = s.words
    if not (_together(s, i - 2, i) and words[i - 1] == "por" and _is(words[i - 2], _SETTINGS)):
        return False
    if i + 1 == len(words) or re.match(r"\s*[,;:)]", s.pieces[i + 1].before):
        return True
    following = s.pieces[i + 1]
    return (
        following.kind == "word"
        and not _OF_A_BODY.fullmatch(following.words[0])
        and not anatomy_groups(list(following.words))
    )


def _follows_slices(s: _Sentence, i: int) -> bool:
    """The phrase ends there, and the sentence speaks of no part of a body."""
    words = s.words
    verb = i - 2 if words[max(0, i - 1)] in _ARTICLES else i - 1
    if (
        verb < 0
        or words[verb] not in _FOLLOW
        or anatomy_groups([w for p in s.pieces for w in p.words])
    ):
        return False
    end = next((k for k in range(i + 1, len(words)) if s.pieces[k].before.strip()), len(words))
    between = " ".join(words[i + 1 : end])
    return _together(s, verb, end - 1) and bool(_BETWEEN_SLICES.fullmatch(between))


def _corrects(words: list[str], i: int) -> bool:
    """ "To correct", "and correct it": the verb, which claims nothing."""
    before, after = words[max(0, i - 1) : i], [*words[i + 1 : i + 3], "", ""]
    if words[i] != "correct" or not before:
        return False
    return before[0] in ("to", "will") or (
        before[0] in ("and", "then", "can")
        and after[0] in ("it", "them", "this", "these", "that")
        and after[1] not in _IS
    )


def _clauses(s: _Sentence) -> list[str]:
    """The words between two stops, as text."""
    found: list[str] = []
    for p, w in zip(s.pieces, s.words, strict=True):
        if found and not re.search(r"[,;:()—–]", p.before):
            found[-1] += f" {w}"
        else:
            found.append(w)
    return found


def _is_a_step(words: list[str], i: int) -> bool:
    """Whether "operations" means those of the workshop: "I read the operations"."""
    after = " ".join(words[i + 1 :])
    if _LIBRARY_HAS.search(" ".join(words[:i])):
        return not re.search(r"\b(?:you|your|usted|patient|paciente)\b", after)
    if of_the_library := _STEPS_AFTER.match(after):
        after = after[of_the_library.end() :].strip()
    elif not _STEPS_BEFORE.search(" ".join(words[:i])):
        return False
    return not _NOT_A_STEP_IF.match(after)


def _reads_not_better(s: _Sentence, i: int) -> bool:
    """'"better" is false': the field of a hold-out test, in quotation marks, read out."""
    return (
        i >= 2
        and s.words[i - 2] == "better"
        and s.words[i - 1] in ("es", "is")
        and s.words[i] in ("falso", "false")
        and bool(re.search(r"[\"“«]$", s.pieces[i - 2].before))
    )


def _comparisons() -> list[str]:
    listed = load("forbidden_terms.json")["categories"]["comparison"]
    return [t for x in LANGUAGES for t in listed[x]]


def _stem(word: str) -> str:
    return re.sub(r"(?:os|as|es|o|a|e|s|er|ly)$", "", word) if len(word) > 3 else word


def _dicts(value: Any) -> list[dict[str, Any]]:
    return [x for x in value if isinstance(x, dict)] if isinstance(value, list) else []


def sentences_of(pieces: list[Piece]) -> list[_Sentence]:
    """A line that ends with a colon stands above the lines under it, up to an empty line."""
    found: list[_Sentence] = []
    heading: list[Piece] = []
    under = False
    for n, p in enumerate(pieces):
        if p.kind == "end":
            if found and "?" in p.before:
                found[-1].question = True
            break
        if n == 0 or _ENDS.search(p.before):
            if n and "?" in p.before:
                found[-1].question = True
            if "\n" in p.before:
                if re.search(r":\s*\n", p.before):
                    heading, under = found[-1].pieces, False
                elif under and re.search(r"\n\s*\n", p.before):
                    heading = []
                under = True
            found.append(_Sentence([], heading=heading))
        found[-1].pieces.append(p)
    return found


__all__ = [
    "KEEPS",
    "NO",
    "NOT_SIZES",
    "TURNS",
    "ModellingCheck",
    "Piece",
    "names_in",
    "one",
    "sentences_of",
]
