"""The structure table is built from what the model reports, by name and never by number."""

import json
from importlib import resources

import pytest

from trasluz.core.structures import StructureTable
from trasluz.segment.table import (
    build_table,
    colour_for,
    excluded_classes,
    names_review_status,
    side_of,
    unnamed_classes,
)

CLASSES = {1: "spleen", 7: "kidney_left", 3: "kidney_right", 9: "rib_left_3", 4: "intervertebral_discs"}
SNOMED = {"spleen": "78961009", "kidney_left": "64033007", "kidney_right": "64033007"}


def test_rows_follow_the_reported_classes(tmp_path):
    table = build_table(CLASSES, SNOMED, "model 1", CLASSES)
    left = table.by_key("kidney_left")
    assert (left.label, left.side, left.group, left.snomed_code) == (7, "left", "organ", "64033007")
    assert (left.name_en, left.name_es) == ("left kidney", "riñón izquierdo")
    assert table.by_key("rib_left_3").side == "left"
    assert table.by_key("intervertebral_discs").snomed_code is None  # no code shipped: no code shown
    table.save(tmp_path / "t.json")
    assert StructureTable.load(tmp_path / "t.json") == table


def test_renumbered_classes_keep_name_code_and_colour():
    a = build_table({1: "liver"}, {"liver": "10200004"}, "m", [1]).structures[0]
    b = build_table({42: "liver"}, {"liver": "10200004"}, "m", [42]).structures[0]
    assert b.label == 42
    assert a.model_dump(exclude={"label"}) == b.model_dump(exclude={"label"})


def test_only_present_labels_get_a_row():
    assert [s.key for s in build_table(CLASSES, SNOMED, "m", [1, 9]).structures] == ["spleen", "rib_left_3"]


def test_unknown_class_keeps_its_key_and_is_listed():
    s = build_table({5: "new_part_right"}, {}, "m", [5]).structures[0]
    assert (s.name_en, s.group, s.side) == ("new part right", None, "right")
    assert unnamed_classes(["new_part_right", "liver"]) == ["new_part_right"]


def test_classes_that_name_a_disease_are_refused():
    assert excluded_classes() == {"kidney_cyst_left", "kidney_cyst_right"}
    with pytest.raises(ValueError):
        build_table({23: "kidney_cyst_left"}, {}, "m", [23])


@pytest.mark.parametrize(
    ("key", "side"), [("femur_left", "left"), ("rib_right_12", "right"), ("liver", None), ("atrial_appendage_left", "left")]
)
def test_side_from_the_class_name(key, side):
    assert side_of(key) == side


def test_pair_shares_a_colour():
    assert colour_for("femur_left", "bone") == colour_for("femur_right", "bone")
    assert colour_for("femur_left", "bone") != colour_for("sternum", "bone")


def test_name_resource_is_complete_and_marked_for_review():
    text = resources.files("trasluz.segment").joinpath("resources/structure_names.json").read_text("utf-8")
    data = json.loads(text)
    assert names_review_status() == "needs review by a clinician and a native medical translator"
    assert not excluded_classes() & set(data["names"])
    words = {"left": ("izquierdo", "izquierda", "izquierdos"), "right": ("derecho", "derecha", "derechos")}
    for key, n in data["names"].items():
        assert set(n) == {"group", "clinical_name", "name_en", "name_es"} and all(n.values()), key
        side = side_of(key)
        for s, spanish in words.items():
            has_es = any(w in n["name_es"].split() for w in spanish)
            assert has_es == (side == s), key
            assert (s in n["name_en"].split()) == (side == s), key
            assert (s in n["clinical_name"].lower().split()) == (side == s), key


def test_codes_the_model_ships_wrongly_are_corrected():
    """Meanings looked up on tx.fhir.org, SNOMED CT International Edition 20260701."""
    classes = {1: "subclavian_artery_left", 2: "subclavian_artery_right", 3: "hip_left", 4: "hip_right"}
    shipped = {
        "subclavian_artery_left": "29700009",  # the right artery
        "subclavian_artery_right": "29700009",
        "hip_left": "29836001",  # the hip region, not the bone
        "hip_right": "29836001",
    }
    table = build_table(classes, shipped, "model", classes)
    assert table.by_key("subclavian_artery_left").snomed_code == "85235006"
    assert table.by_key("subclavian_artery_right").snomed_code == "29700009"
    assert table.by_key("hip_left").snomed_code == table.by_key("hip_right").snomed_code == "28254004"


def test_a_model_whose_table_was_corrected_keeps_its_own_codes():
    classes = {1: "subclavian_artery_left"}
    table = build_table(classes, {"subclavian_artery_left": "85235006"}, "model", classes)
    assert table.by_key("subclavian_artery_left").snomed_code == "85235006"
    other = build_table(classes, {"subclavian_artery_left": "36765005"}, "model", classes)
    assert other.by_key("subclavian_artery_left").snomed_code == "36765005"


def test_every_level_is_named_as_an_estimate():
    """The register of risks asks for it: a level is the model's count, not a fact of the scan."""
    path = resources.files("trasluz.segment").joinpath("resources/structure_names.json")
    names = json.loads(path.read_text("utf-8"))["names"]
    levels = [k for k in names if k.startswith(("vertebrae_", "intervertebral_disc_"))]
    assert len(levels) == 7 + 12 + 6 + 1 + 25
    for key in levels:
        n = names[key]
        assert n["clinical_name"].endswith("(level estimated)"), key
        assert n["name_en"].endswith("(estimated level)") and n["name_es"].endswith("(nivel estimado)"), key


def test_structures_of_the_spine_model_have_a_name_and_a_code():
    from trasluz.segment.spine import CLASSES as SPINE
    from trasluz.segment.table import OWN_CODES

    assert unnamed_classes(SPINE.values()) == []
    discs = [k for k in SPINE.values() if k.startswith("intervertebral_disc_")]
    assert {k for k in discs if k not in OWN_CODES} == {"intervertebral_disc_L5_L6"}
    assert len(set(OWN_CODES.values())) == len(OWN_CODES)
