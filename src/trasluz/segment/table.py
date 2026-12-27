"""From the classes a model reports to the structure table of this project."""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from functools import cache
from importlib import resources

from trasluz.core.structures import Side, Structure, StructureTable
from trasluz.design import colour_for

#: Codes the model's own table gives wrongly: (class, code it ships) to the code of the
#: structure itself. Meanings as returned by tx.fhir.org on 2026-12-27 for SNOMED CT
#: International Edition 20260701. Keyed by the shipped code as well, so a model whose
#: table has been corrected is left alone.
CODE_CORRECTIONS: dict[tuple[str, str], str] = {
    # shipped: "Structure of right subclavian artery"; this: "Structure of left subclavian artery"
    ("subclavian_artery_left", "29700009"): "85235006",
    # shipped: "Hip region structure", a region; this: "Innominate bone structure", the bone
    ("hip_left", "29836001"): "28254004",
    ("hip_right", "29836001"): "28254004",
}

#: Codes for structures of other models, which ship none. Looked up in the same way on the same
#: day; each disc's entry names both its vertebrae ("Intervertebral disc, L4-L5"). A disc next to
#: a sixth lumbar vertebra has no code here, and is shown without one.
OWN_CODES: dict[str, str] = {
    "spinal_canal": "61853006",
    "intervertebral_disc_C2_C3": "1078209008",
    "intervertebral_disc_C3_C4": "58820006",
    "intervertebral_disc_C4_C5": "49400002",
    "intervertebral_disc_C5_C6": "73959003",
    "intervertebral_disc_C6_C7": "75095006",
    "intervertebral_disc_C7_T1": "37414007",
    "intervertebral_disc_T1_T2": "40908007",
    "intervertebral_disc_T2_T3": "6004007",
    "intervertebral_disc_T3_T4": "2620004",
    "intervertebral_disc_T4_T5": "82965004",
    "intervertebral_disc_T5_T6": "72692000",
    "intervertebral_disc_T6_T7": "74401007",
    "intervertebral_disc_T7_T8": "28693002",
    "intervertebral_disc_T8_T9": "9188009",
    "intervertebral_disc_T9_T10": "113209001",
    "intervertebral_disc_T10_T11": "34959001",
    "intervertebral_disc_T11_T12": "1537001",
    "intervertebral_disc_T12_L1": "76206002",
    "intervertebral_disc_L1_L2": "80064006",
    "intervertebral_disc_L2_L3": "67459009",
    "intervertebral_disc_L3_L4": "62551000",
    "intervertebral_disc_L4_L5": "84020006",
    "intervertebral_disc_L5_S1": "715056000",
}


@cache
def _resource() -> dict:
    text = resources.files("trasluz.segment").joinpath("resources/structure_names.json").read_text("utf-8")
    return json.loads(text)


def excluded_classes() -> frozenset[str]:
    """Classes that name a disease. Their voxels never leave the segmentation stage."""
    return frozenset(_resource()["excluded_classes"]["keys"])


def merged_classes() -> dict[str, str]:
    """Excluded class to the organ that receives its voxels (decision 23)."""
    return dict(_resource()["excluded_classes"].get("merge_into", {}))


def names_review_status() -> str:
    return _resource()["_review"]


def side_of(key: str) -> Side | None:
    """The patient's side from a class name: ``kidney_left``, ``rib_right_3``."""
    parts = key.split("_")
    if "left" in parts:
        return "left"
    if "right" in parts:
        return "right"
    return None


def unnamed_classes(keys: Iterable[str]) -> list[str]:
    """Classes without an authored name, for example after a model update."""
    names = _resource()["names"]
    return sorted(k for k in keys if k not in names and k not in excluded_classes())


def build_table(
    classes: Mapping[int, str],
    snomed: Mapping[str, str],
    model: str,
    labels: Iterable[int],
    models: Mapping[int, str] | None = None,
) -> StructureTable:
    """Rows for ``labels``, the integers present in one label map.

    ``classes`` and ``snomed`` come from the installed model, never from this package.
    A class without an authored name keeps its key as its name. ``models`` names the model of
    a label where it is another than ``model``.
    """
    names = _resource()["names"]
    rows = []
    for label in sorted(labels):
        key = classes[label]
        if key in excluded_classes():
            raise ValueError("an excluded class reached the structure table")
        fallback = key.replace("_", " ")
        n = names.get(key, {})
        group = n.get("group")
        code = snomed.get(key) or OWN_CODES.get(key)
        code = CODE_CORRECTIONS.get((key, code), code)
        rows.append(
            Structure(
                label=label,
                key=key,
                snomed_code=code,
                clinical_name=n.get("clinical_name", fallback),
                name_en=n.get("name_en", fallback),
                name_es=n.get("name_es", fallback),
                side=side_of(key),
                group=group,
                colour=colour_for(key, group),
                model=(models or {}).get(label, model),
            )
        )
    return StructureTable(structures=rows)
