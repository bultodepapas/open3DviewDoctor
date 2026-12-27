"""Which skills apply: rules on technical facts, in layers.

A study is first identified: what kind of images it holds and which parts of the body they show,
each with the source that says so. Then every layer adds its skills:

    always          the core rules, and how to identify a study
    kind            one per kind of image: CT, MR, radiograph, anything else
    part            one per part of the body, whatever the kind of image
    kind_and_part   what holds only for this kind of image of this part
    reader          who reads the explanation
    work            pictures, modelling, auditing
    work_and_part   how to model this part

A part is read off the structures that were found, because a scan always holds parts of its
neighbours: a chest scan contains some liver, an abdominal one some lung. So a part counts when a
structure typical of it lies *whole* inside the scan. Before a build, the scanner's coded body part
and what a person stated name it. Only where none of these does, what the agent says it sees is
taken. The rules only choose instructions. A wrong choice costs the agent some advice, never a
fact, and nothing is shown to a user because of it.
"""

from __future__ import annotations

from collections.abc import Collection
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .facts import PART_OF_REGION, SkillFacts
from .library import ALWAYS, _skills

READ_SERIES = "read-series"
XRAY, OTHER = "kind-xray", "kind-other"
LAYERS = ("always", "kind", "part", "kind_and_part", "reader", "work", "work_and_part")
Source = Literal["labelled_structures", "scanner_code", "person", "agent"]

_RADIOGRAPH = frozenset({"CR", "DX"})
#: Scans of a kind the pipeline does not use. Screenshots and unknown objects ("SC", "OT",
#: "OTHER") accompany most studies, so they count only when there is nothing else.
_OTHER_SCANS = frozenset({"MG", "US", "PT", "NM", "XA", "RF"})
_KIND_SKILL = {"CT": "kind-ct", "MR": "kind-mr"}

#: What holds only for one kind of image of one part. A pair that is missing has no such skill.
_PAIR = {
    ("CT", "chest"): "ct-chest",
    ("CT", "abdomen_pelvis"): "ct-abdomen-pelvis",
    ("CT", "trunk"): "ct-trunk-whole-body",
    ("CT", "head_neck"): "ct-head-neck",
    ("CT", "brain"): "ct-head-neck",
    ("CT", "spine"): "ct-spine",
    ("CT", "limb"): "ct-bone-extremity",
    ("CT", "upper_limb"): "ct-bone-extremity",
    ("CT", "lower_limb"): "ct-bone-extremity",
    ("MR", "chest"): "mr-chest",
    ("MR", "abdomen_pelvis"): "mr-abdomen-pelvis",
    ("MR", "brain"): "mr-brain",
    ("MR", "spine"): "mr-spine",
    ("MR", "limb"): "mr-joint",
    ("MR", "upper_limb"): "mr-joint",
    ("MR", "lower_limb"): "mr-joint",
}
#: A region stated by a person: the pairs above, by the name the tests and the documents use.
_STATED = {pair: name for pair, name in _PAIR.items() if pair[1] in PART_OF_REGION}
#: The parts a skill for a pair stands for. The limbs are told apart by the bones that were found.
_PARTS_OF_PAIR = {
    "ct-chest": ("chest",),
    "ct-abdomen-pelvis": ("abdomen_pelvis",),
    "ct-trunk-whole-body": ("chest", "abdomen_pelvis"),
    "ct-head-neck": ("head_neck",),
    "ct-spine": ("spine",),
    "mr-chest": ("chest",),
    "mr-abdomen-pelvis": ("abdomen_pelvis",),
    "mr-brain": ("brain",),
    "mr-spine": ("spine",),
}
_LIMB_PAIRS = frozenset({"ct-bone-extremity", "mr-joint"})
_UPPER = ("humerus_", "scapula_", "clavicula_")
_LOWER = ("femur_", "hip_")

_MODELLING = {"modeller": "blender-modeller", "auditor": "model-auditor"}
#: How to model a part, where the skill is not called after it: bones and joints are modelled the
#: same way in an arm and in a leg.
_MODEL_OF = {"upper_limb": "model-limb", "lower_limb": "model-limb"}


class Identified(BaseModel):
    """What a study is, as far as rules can tell, and the skills that follow from it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kinds: list[str] = Field(
        description="'CT', 'MR', 'xray', 'other', and 'unclear' for a volume that does not say "
        "whether it is CT or MR, or a CT or MR that cannot be used. Empty: nothing usable."
    )
    parts: dict[str, Source] = Field(description="Part of the body to the source that names it.")
    part_unknown: bool = Field(
        description="There are images of a kind that has parts, and no source names one."
    )
    skills: dict[str, list[str]] = Field(description="Layer to the names of its skills.")

    def names(self) -> list[str]:
        return list(dict.fromkeys(n for layer in LAYERS for n in self.skills[layer]))


def select_skills(facts: SkillFacts) -> list[str]:
    """Names of the skills to load, layer by layer, the core rules first."""
    return identify(facts).names()


def identify(facts: SkillFacts) -> Identified:
    have = _skills().keys()
    pairs = _regional(facts)
    parts = _parts(facts)
    kinds, by_kind = _for_images(facts, bool(pairs))
    if facts.modality in _KIND_SKILL and not pairs:
        # No structures say it, or none yet: the pair follows from the part another source names.
        pairs = list(dict.fromkeys(_PAIR[k] for p in parts if (k := (facts.modality, p)) in _PAIR))
    skills: dict[str, list[str]] = {layer: [] for layer in LAYERS}
    skills["always"] = list(ALWAYS)
    skills["kind"] = by_kind
    skills["part"] = [n for p in parts if (n := f"part-{p.replace('_', '-')}") in have]
    skills["kind_and_part"] = pairs
    if facts.audience is not None:
        skills["reader"].append(f"explain-{facts.audience}")
    if facts.studio:
        skills["work"].append("studio-blender")
    if facts.modelling is not None:
        skills["work"] += [_MODELLING[facts.modelling], "model-eyes"]
    if facts.modelling is not None and facts.modality is not None:  # else there is no model
        by_part = (_MODEL_OF.get(p, f"model-{p.replace('_', '-')}") for p in parts)
        skills["work_and_part"] = [n for n in dict.fromkeys(by_part) if n in have]
    with_parts = facts.modality is not None or bool(facts.other_kinds & _RADIOGRAPH)
    return Identified(
        kinds=kinds, parts=parts, part_unknown=with_parts and not parts, skills=skills
    )


def _parts(facts: SkillFacts) -> dict[str, Source]:
    parts: dict[str, Source] = {}
    if facts.structures:
        found = facts.structures.keys()
        # Only what the structures themselves say: a pair can also follow from a person's word.
        for pair in _by_structures(facts):
            for part in _PARTS_OF_PAIR.get(pair, ()):
                parts.setdefault(part, "labelled_structures")
            if pair == "ct-head-neck" and facts.structures.get("brain"):
                parts.setdefault("brain", "labelled_structures")  # whole, and not a cut remainder
            if pair in _LIMB_PAIRS:
                if any(k.startswith(_UPPER) for k in found):
                    parts.setdefault("upper_limb", "labelled_structures")
                if any(k.startswith(_LOWER) for k in found):
                    parts.setdefault("lower_limb", "labelled_structures")
    for part in sorted(facts.coded_parts) + (["spine"] if facts.coded_spine else []):
        parts.setdefault(part, "scanner_code")
    for part in PART_OF_REGION.get(facts.region or "", ()):
        parts.setdefault(part, "person")
    if not parts and facts.seen_part is not None:
        parts[facts.seen_part] = "agent"
    return parts


def _for_images(facts: SkillFacts, regional: bool) -> tuple[list[str], list[str]]:
    kinds: list[str] = []
    names: list[str] = []
    if facts.modality is not None:
        kinds.append(facts.modality if facts.modality in _KIND_SKILL else "unclear")
        if facts.modality in _KIND_SKILL and _KIND_SKILL[facts.modality] in _skills():
            names.append(_KIND_SKILL[facts.modality])
        # Before a build the stacks have to be read. Without a region this is all there is to say.
        if facts.structures is None or not regional:
            names.append(READ_SERIES)
    if facts.other_kinds & _RADIOGRAPH:
        kinds.append("xray")
        names.append(XRAY)
    if facts.other_kinds & _OTHER_SCANS or not names:
        kinds.append("other")
        names.append(OTHER)
    return list(dict.fromkeys(kinds)) if facts.modality or facts.other_kinds else [], names


def _regional(facts: SkillFacts) -> list[str]:
    if facts.modality not in ("CT", "MR"):
        return []
    names = []
    if facts.region is not None and (facts.modality, facts.region) in _STATED:
        names.append(_STATED[facts.modality, facts.region])
    if facts.coded_spine:
        names.append(_STATED[facts.modality, "spine"])
    return list(dict.fromkeys(names + _by_structures(facts)))


def _by_structures(facts: SkillFacts) -> list[str]:
    """The pairs that the labelled structures show. A coded spine narrows them to the spine: its
    scans hold whole organs at the side that nobody asked about."""
    if facts.modality not in _KIND_SKILL or not facts.structures:
        return []
    found = facts.structures.keys()
    if facts.coded_spine:
        seen = _MR_SPINE & found or any(k.startswith("vertebrae_") for k in found)
        return [_PAIR[facts.modality, "spine"]] if seen else []
    whole = {k for k, is_whole in facts.structures.items() if is_whole}
    return (_ct_regions if facts.modality == "CT" else _mr_regions)(found, whole)


_KIDNEYS_BLADDER = frozenset({"kidney_left", "kidney_right", "urinary_bladder"})
_UPPER_LOBES = frozenset({"lung_upper_lobe_left", "lung_upper_lobe_right"})
_LONG_BONES = frozenset({"femur_left", "femur_right", "humerus_left", "humerus_right"})
_GIRDLES = frozenset(
    {"hip_left", "hip_right", "scapula_left", "scapula_right", "clavicula_left", "clavicula_right"}
)
_MR_SPINE = frozenset({"vertebrae", "intervertebral_discs", "spinal_cord"})


def _ct_regions(found: Collection[str], whole: Collection[str]) -> list[str]:
    names = []
    chest = "heart" in whole or whole >= _UPPER_LOBES
    abdomen = bool(whole & _KIDNEYS_BLADDER)
    if chest and abdomen:
        names.append("ct-trunk-whole-body")
    elif chest:
        names.append("ct-chest")
    elif abdomen:
        names.append("ct-abdomen-pelvis")
    if {"skull", "brain"} & found or (not names and "thyroid_gland" in whole):
        names.append("ct-head-neck")
    if chest or abdomen:
        return names
    if sum(k.startswith("vertebrae_") for k in whole) >= 2:
        names.append("ct-spine")
    if _LONG_BONES & found or (not names and _GIRDLES & found):
        names.append("ct-bone-extremity")
    return names


def _mr_regions(found: Collection[str], whole: Collection[str]) -> list[str]:
    if whole & (_KIDNEYS_BLADDER | {"liver", "spleen"}):
        return ["mr-abdomen-pelvis"]
    if "brain" in whole:
        return ["mr-brain"]
    if "heart" in whole:
        return ["mr-chest"]
    names = []
    if _MR_SPINE & found or any(k.startswith("vertebrae_") for k in found):
        names.append("mr-spine")
    elif "brain" in found:
        names.append("mr-brain")
    if _LONG_BONES & found or (not names and _GIRDLES & found):
        names.append("mr-joint")
    return names
