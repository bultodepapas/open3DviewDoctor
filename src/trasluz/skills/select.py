"""Which skills apply: rules on technical facts, never a model's guess.

The region is read off the structures that were found, because a scan always holds parts of its
neighbours: a chest scan contains some liver, an abdominal one some lung. So a region counts when a
structure typical of it lies *whole* inside the scan. The rules only choose instructions. A wrong
choice costs the agent some advice, never a fact, and nothing is shown to a user because of it.
"""

from __future__ import annotations

from collections.abc import Collection

from .facts import SkillFacts
from .library import CORE

READ_SERIES = "read-series"
XRAY, UNSUPPORTED = "xray-2d", "unsupported-modalities"

_RADIOGRAPH = frozenset({"CR", "DX"})
#: Scans of a kind the pipeline does not use. Screenshots and unknown objects ("SC", "OT",
#: "OTHER") accompany most studies, so they count only when there is nothing else.
_OTHER_SCANS = frozenset({"MG", "US", "PT", "NM", "XA", "RF"})

#: A region stated by a person. A pair that is missing here has no skill of its own.
_STATED = {
    ("CT", "chest"): "ct-chest",
    ("CT", "abdomen_pelvis"): "ct-abdomen-pelvis",
    ("CT", "trunk"): "ct-trunk-whole-body",
    ("CT", "head_neck"): "ct-head-neck",
    ("CT", "brain"): "ct-head-neck",
    ("CT", "spine"): "ct-spine",
    ("CT", "limb"): "ct-bone-extremity",
    ("MR", "abdomen_pelvis"): "mr-abdomen-pelvis",
    ("MR", "brain"): "mr-brain",
    ("MR", "spine"): "mr-spine",
    ("MR", "limb"): "mr-joint",
}

_MODELLING = {"modeller": "blender-modeller", "auditor": "model-auditor"}

_KIDNEYS_BLADDER = frozenset({"kidney_left", "kidney_right", "urinary_bladder"})
_UPPER_LOBES = frozenset({"lung_upper_lobe_left", "lung_upper_lobe_right"})
_LONG_BONES = frozenset({"femur_left", "femur_right", "humerus_left", "humerus_right"})
_GIRDLES = frozenset(
    {"hip_left", "hip_right", "scapula_left", "scapula_right", "clavicula_left", "clavicula_right"}
)
_MR_SPINE = frozenset({"vertebrae", "intervertebral_discs", "spinal_cord"})


def select_skills(facts: SkillFacts) -> list[str]:
    """Names of the skills to load, the core rules first."""
    names = [CORE, *_for_images(facts)]
    if facts.audience is not None:
        names.append(f"explain-{facts.audience}")
    if facts.studio:
        names.append("studio-blender")
    if facts.modelling is not None:
        names += [_MODELLING[facts.modelling], "model-eyes"]
    return list(dict.fromkeys(names))


def _for_images(facts: SkillFacts) -> list[str]:
    names: list[str] = []
    if facts.modality is not None:
        regional = _regional(facts)
        # Before a build the stacks have to be read. Without a region this is all there is to say.
        if facts.structures is None or not regional:
            names.append(READ_SERIES)
        names += regional
    if facts.other_kinds & _RADIOGRAPH:
        names.append(XRAY)
    if facts.other_kinds & _OTHER_SCANS or not names:
        names.append(UNSUPPORTED)
    return names


def _regional(facts: SkillFacts) -> list[str]:
    if facts.modality not in ("CT", "MR"):
        return []
    names = []
    if facts.region is not None and (facts.modality, facts.region) in _STATED:
        names.append(_STATED[facts.modality, facts.region])
    if facts.coded_spine:
        names.append(_STATED[facts.modality, "spine"])
    elif facts.structures:
        found = facts.structures.keys()
        whole = {k for k, is_whole in facts.structures.items() if is_whole}
        names += (_ct_regions if facts.modality == "CT" else _mr_regions)(found, whole)
    return list(dict.fromkeys(names))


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
    names = []
    if _MR_SPINE & found or any(k.startswith("vertebrae_") for k in found):
        names.append("mr-spine")
    elif "brain" in found:
        names.append("mr-brain")
    if _LONG_BONES & found or (not names and _GIRDLES & found):
        names.append("mr-joint")
    return names
