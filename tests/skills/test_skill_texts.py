"""What the skills say: valid headers, only names that exist in the code, no word of disease outside
the sections that forbid it, and wording that matches the approved phrases."""

from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from trasluz.core.gates import Outcome
from trasluz.core.report import NOTICE_EN, NOTICE_ES
from trasluz.explain.phrases import find_terms, load, phrase, words
from trasluz.explain.render import PLACEHOLDER
from trasluz.modeler import phrases as modelling_phrases
from trasluz.modeler.workspace import operations
from trasluz.segment.table import _resource
from trasluz.skills import CORE, LAYERS, list_skills, load_skill, system_prompt
from trasluz.skills.library import ALWAYS, parse
from trasluz.tools import errors, reasons, wording
from trasluz.tools.handlers import TOOLS
from trasluz.tools.schemas import json_schema

ROOT = Path(__file__).resolve().parents[2]
SOURCES = {p.parent.name: p.read_text(encoding="utf-8") for p in ROOT.glob("skills/*/SKILL.md")}
NAMES = sorted(SOURCES)
NEVER = "## Never say"

#: The classes of ``total_mr`` in TotalSegmentator 2.18.0, from its README, without left and right.
#: https://raw.githubusercontent.com/wasserth/TotalSegmentator/v2.18.0/README.md
# fmt: off
MR_CLASSES = {
    "spleen", "kidney", "gallbladder", "liver", "stomach", "pancreas", "adrenal_gland", "lung",
    "esophagus", "small_bowel", "duodenum", "colon", "urinary_bladder", "prostate", "sacrum",
    "vertebrae", "intervertebral_discs", "spinal_cord", "heart", "aorta", "inferior_vena_cava",
    "portal_vein_and_splenic_vein", "iliac_artery", "iliac_vena", "humerus", "scapula",
    "clavicula", "femur", "hip", "gluteus_maximus", "gluteus_medius", "gluteus_minimus",
    "autochthon", "iliopsoas", "brain",
}
# fmt: on
ONLY_MR = {"vertebrae", "intervertebral_discs", "lung_left", "lung_right"}
#: What the spine model adds on MR (``trasluz.segment.spine``): single vertebrae, single discs, canal.
SPINE_KEY = re.compile(r"vertebrae_[CTL]\d+|intervertebral_disc_\w+|spinal_canal")
STRUCTURES = set(_resource()["names"])


def _studio():
    spec = importlib.util.spec_from_file_location(
        "studio_validate_job", ROOT / "studio/validate_job.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


STUDIO = _studio()


def _schema_words(node) -> set[str]:
    """Field names and fixed values anywhere in a JSON Schema."""
    if isinstance(node, list):
        return set().union(*map(_schema_words, node))
    if not isinstance(node, dict):
        return set()
    found = set(node.get("properties", {})) | {v for v in node.get("enum", []) if v}
    if "const" in node:
        found.add(str(node["const"]))
    return found | _schema_words(list(node.values()))


def _keys(node) -> set[str]:
    if not isinstance(node, dict):
        return set()
    return set(node) | set().union(set(), *map(_keys, node.values()))


def _known_words() -> set[str]:
    known = set(NAMES) | STRUCTURES | _keys(load("phrases.json")) | _keys(wording._load())
    known |= set(errors.MESSAGES) | set(reasons._SAME) | set(reasons._SHOWN.values())
    known |= {o.value for o in Outcome}
    for tool in TOOLS:
        known.add(tool.name)
        known |= _schema_words(json_schema(tool.input, "validation"))
        known |= _schema_words(json_schema(tool.output, "serialization"))
    for (template, _), fields in STUDIO.SPECS.items():
        known |= {template, *fields}
    known |= {"template", "version", *STUDIO.VIEWS, *STUDIO.LANGUAGES, *STUDIO.THEMES}
    # The modeller's skills: the codes of its own phrases and what an operation can be given.
    known |= _keys(modelling_phrases._load())
    known |= {p for o in operations().values() for p in o["parameters"]} | {
        "mask", "outline", "main", "bridge1"
    }  # fmt: skip
    known |= set(LAYERS)
    return known | {".glb", ".nii.gz", ".."}  # what the validator demands of a path


def _instructions(name: str) -> str:
    return parse(SOURCES[name]).instructions


def _before_never(name: str) -> str:
    """Header and instructions up to the one section that may name what is excluded."""
    return SOURCES[name].split(NEVER)[0]


def _code_words(text: str) -> list[str]:
    text = re.sub(r"```.*?```", "", text, flags=re.DOTALL)
    return re.findall(r"`([^`\n]+)`", text)


def _approved() -> list[str]:
    found = [NOTICE_EN, NOTICE_ES]

    def collect(node):
        if isinstance(node, dict):
            if isinstance(node.get("en"), str):
                found.extend((node["en"], node["es"]))
            for value in node.values():
                collect(value)

    for source in (load("phrases.json"), wording._load()):
        collect({k: v for k, v in source.items() if not k.startswith("_")})
    return sorted(found, key=len, reverse=True)


def _without_approved(text: str) -> str:
    text = " ".join(text.split())
    for sentence in _approved():
        if len(sentence) > 25:  # a short label may stand inside another word
            text = re.sub(re.escape(sentence.rstrip(".")), " | ", text, flags=re.IGNORECASE)
    return text


def _sayings(name: str) -> list[tuple[str, str]]:
    return re.findall(r"^> (EN|ES): (.+)$", _instructions(name), flags=re.MULTILINE)


# -- form -------------------------------------------------------------------


@pytest.mark.parametrize("name", NAMES)
def test_header_follows_the_agent_skills_format(name):
    skill = parse(SOURCES[name])
    assert skill.name == name
    assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name) and len(name) <= 64
    assert 1 <= len(skill.description) <= 1024
    assert re.search(r"\b(Use it|Load it)\b", skill.description), "says when to use it"
    header = SOURCES[name].split("---\n")[1].splitlines()
    assert {line.split(": ")[0] for line in header} == {"name", "description", "license"}
    for line in header:
        value = line.split(": ", 1)[1]
        # A plain YAML scalar, so that any YAML reader gives the same text.
        assert ": " not in value and " #" not in value and re.match(r"[A-Za-z]", value)


@pytest.mark.parametrize("name", NAMES)
def test_a_skill_is_short_enough_to_load_whole(name):
    assert len(SOURCES[name].split()) <= 1500
    assert len(SOURCES[name].splitlines()) < 500


def test_the_package_holds_an_exact_copy():
    done = subprocess.run(
        [sys.executable, str(ROOT / "skills/build.py"), "--check"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, f"run python skills/build.py\n{done.stderr}"
    assert [s.name for s in list_skills()] == NAMES


def test_a_header_that_is_not_plain_is_refused():
    for bad in ("no header", "---\nname x\n---\n\ntext", "---\nname: a\nname: b\n---\n\ntext"):
        with pytest.raises(ValueError):
            parse(bad)


# -- only what exists -------------------------------------------------------


@pytest.mark.parametrize("name", NAMES)
def test_every_code_word_exists_in_the_code(name):
    known = _known_words()
    unknown = []
    for word in _code_words(SOURCES[name]):
        if placeholder := PLACEHOLDER.fullmatch(word):
            assert placeholder.group(1).split(":")[0] in {"name", "tier", "state", "reasons", "n"}
        elif "/" in word:
            assert (ROOT / word).exists(), word
        elif word not in known and not re.fullmatch(r"s\d{1,4}", word):
            unknown.append(word)
    assert not unknown


@pytest.mark.parametrize("name", NAMES)
def test_every_document_named_exists(name):
    for path in re.findall(r"\b(?:docs|studio|src|skills)/[\w./-]+\.\w+", SOURCES[name]):
        assert (ROOT / path).is_file(), path


def test_mr_classes_fit_the_approved_names():
    keys = {k for k in STRUCTURES if re.sub(r"_(left|right)$", "", k) in MR_CLASSES}
    assert len(keys) == 50  # the number docs/research/01 gives for the task
    assert keys >= ONLY_MR


@pytest.mark.parametrize("name", [n for n in NAMES if n.startswith(("ct-", "mr-"))])
def test_a_regional_skill_names_only_classes_of_its_task(name):
    named = set(_code_words(SOURCES[name])) & STRUCTURES
    if name.startswith("mr-"):
        wrong = {k for k in named if re.sub(r"_(left|right)$", "", k) not in MR_CLASSES}
        if name == "mr-spine":
            wrong = {k for k in wrong if not SPINE_KEY.fullmatch(k)}
    else:
        wrong = named & ONLY_MR
    # The spine skill for CT says that this class exists for MR only.
    assert wrong <= ({"intervertebral_discs"} if name == "ct-spine" else set())


def test_the_core_rules_name_every_tool():
    assert {t.name for t in TOOLS} <= set(_code_words(SOURCES[CORE]))


def test_the_studio_example_passes_the_real_validator():
    (example,) = re.findall(r"```json\n(.*?)```", SOURCES["studio-blender"], flags=re.DOTALL)
    job = json.loads(example)
    STUDIO.check(job)
    assert set(job["focus"]) | set(job["hide"]) <= STRUCTURES


def test_the_studio_table_lists_every_template():
    rows = re.findall(r"^\| `(\w+)` \| (\d+) \|", SOURCES["studio-blender"], flags=re.MULTILINE)
    assert {(name, int(version)) for name, version in rows} == set(STUDIO.SPECS)


# -- the boundary of what may be said ---------------------------------------


@pytest.mark.parametrize("name", NAMES)
def test_there_is_one_never_say_section_and_it_is_last(name):
    headings = re.findall(r"^#+ .+$", _instructions(name), flags=re.MULTILINE)
    assert headings.count(NEVER) == 1 and headings[-1] == NEVER
    section = _instructions(name).split(NEVER)[1].strip().splitlines()
    assert section and all(line.startswith("- ") for line in section)


@pytest.mark.parametrize("name", NAMES)
def test_no_word_of_disease_outside_the_never_say_section(name):
    category = load("forbidden_terms.json")["categories"]["disease"]
    text = _without_approved(_before_never(name))
    assert find_terms(category["en"] + category["es"], words(text)) == []


def test_the_boundary_check_notices_a_disease_word():
    category = load("forbidden_terms.json")["categories"]["disease"]
    text = _without_approved("The model shows a small cyst. " + phrase("not_assessed_close")["en"])
    assert find_terms(category["en"], words(text)) == ["cyst"]


@pytest.mark.parametrize("name", NAMES)
def test_suggested_sentences_come_in_pairs_and_stay_neutral(name):
    sayings = _sayings(name)
    quoted = re.findall(r"^> .+$", _instructions(name), flags=re.MULTILINE)
    assert len(quoted) == len(sayings), "a quoted line is a sentence to say, marked EN or ES"
    assert [lang for lang, _ in sayings] == ["EN", "ES"] * (len(sayings) // 2)
    categories = load("forbidden_terms.json")["categories"]
    for language, sentence in sayings:
        rest = words(_without_approved(sentence))
        for category in ("disease", "normality", "comparison", "reassurance_or_alarm"):
            assert find_terms(categories[category][language.lower()], rest) == [], sentence
        assert not re.search(r"\d", re.sub(r"\b[23]D\b", "", sentence)), sentence


# -- each statement in one layer ---------------------------------------------


def _layer(name: str) -> str:
    """Siblings of one layer may say the same thing: a reader gets the one for its study."""
    if name in ALWAYS:
        return "always"
    prefix = name.split("-")[0]
    return "pair" if prefix in ("ct", "mr") else prefix


def test_no_statement_stands_in_two_layers():
    # What is left is a pointer or a turn of phrase, and shorter than this.
    seen: dict[str, set[str]] = {}
    for name in NAMES:
        for sentence in re.split(r"(?<=[.:!?])\s+|\n+|\|", _instructions(name)):
            found = re.findall(r"[\w'-]+", sentence.lower())
            if len(found) >= 8:
                seen.setdefault(" ".join(found), set()).add(name)
    twice = {s: sorted(n) for s, n in seen.items() if len({_layer(x) for x in n}) > 1}
    assert not twice


# -- text for a provider without skills -------------------------------------


def test_system_prompt_round_trip():
    names = [CORE, "ct-chest", "explain-patient"]
    text = system_prompt(names)
    parts = re.findall(r'<skill name="([a-z0-9-]+)">\n(.*?)\n</skill>', text, flags=re.DOTALL)
    assert [n for n, _ in parts] == names
    assert all(body == load_skill(n) for n, body in parts)
    assert "---\nname:" not in text


def test_system_prompt_always_starts_with_the_core_rules():
    assert system_prompt(["mr-brain", CORE, "mr-brain"]) == system_prompt([CORE, "mr-brain"])
    assert system_prompt([]) == system_prompt([CORE])


def test_an_unknown_name_is_an_error():
    for name in ("nothing", "../core-rules", ""):
        with pytest.raises(KeyError):
            load_skill(name)
