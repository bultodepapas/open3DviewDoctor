"""The anatomical colours: complete, paired, and apart from each other in every simulated vision."""

from __future__ import annotations

import json
from importlib import resources
from itertools import combinations, pairwise

import pytest

from trasluz.design import colour_for, load_tokens, system_of
from trasluz.design.colour import (
    VISIONS,
    ciede2000,
    contrast_ratio,
    from_hex,
    from_oklch,
    lab_ciede2000,
    oklab_distance,
    oklch,
    simulate,
    worst_separation,
)
from trasluz.design.palette import base_key

# Requirements we set for the palette, in CIEDE2000 units, for the worst of the four visions.
BETWEEN_SYSTEMS = 9.0
BETWEEN_NEIGHBOURS = 4.5

NAMES = json.loads(
    resources.files("trasluz.segment").joinpath("resources/structure_names.json").read_text("utf-8")
)["names"]
ANATOMY = load_tokens()["anatomy"]
STRUCTURES = ANATOMY["structures"]

_SPINE = [
    *(f"vertebrae_C{n}" for n in range(1, 8)),
    *(f"vertebrae_T{n}" for n in range(1, 13)),
    *(f"vertebrae_L{n}" for n in range(1, 6)),
    "vertebrae_S1",
]
# Structures of one system that share a border somewhere in the body.
NEIGHBOURS = [
    *pairwise(_SPINE),
    *((f"rib_{n}", f"rib_{n + 1}") for n in range(1, 12)),
    *((f"rib_{n}", f"vertebrae_T{n}") for n in range(1, 13)),
    *((f"rib_{n}", f"vertebrae_T{n - 1}") for n in range(2, 13)),
    ("vertebrae_L5", "sacrum"),
    ("vertebrae_S1", "sacrum"),
    ("sacrum", "hip"),
    ("hip", "femur"),
    ("scapula", "humerus"),
    ("scapula", "clavicula"),
    ("sternum", "clavicula"),
    ("gluteus_maximus", "gluteus_medius"),
    ("gluteus_medius", "gluteus_minimus"),
    ("aorta", "brachiocephalic_trunk"),
    ("aorta", "common_carotid_artery"),
    ("aorta", "subclavian_artery"),
    ("brachiocephalic_trunk", "subclavian_artery"),
    ("brachiocephalic_trunk", "common_carotid_artery"),
    ("superior_vena_cava", "brachiocephalic_vein"),
    ("inferior_vena_cava", "iliac_vena"),
    ("inferior_vena_cava", "portal_vein_and_splenic_vein"),
    ("esophagus", "stomach"),
    ("esophagus", "liver"),
    # Loops of bowel move: any of these can lie against any other.
    *combinations(("liver", "gallbladder", "stomach", "duodenum", "small_bowel", "colon"), 2),
    ("lung_upper_lobe", "lung_lower_lobe"),
    ("lung_upper_lobe", "lung_middle_lobe"),
    ("lung_middle_lobe", "lung_lower_lobe"),
    ("spleen", "pancreas"),
    ("heart", "atrial_appendage"),
]


def _colour(base: str) -> tuple[int, int, int]:
    return from_hex(STRUCTURES[base]["colour"])


# Published values of the CIEDE2000 test data: Sharma, Wu and Dalal 2005, table 1.
@pytest.mark.parametrize(
    ("lab1", "lab2", "expected"),
    [
        ((50, 2.6772, -79.7751), (50, 0, -82.7485), 2.0425),
        ((50, 0, 0), (50, -1, 2), 2.3669),
        ((50, 2.5, 0), (73, 25, -18), 27.1492),
        ((60.2574, -34.0099, 36.2677), (60.4626, -34.1751, 39.4387), 1.2644),
        ((2.0776, 0.0795, -1.1350), (0.9033, -0.0636, -0.5514), 0.9082),
    ],
)
def test_ciede2000_matches_the_published_data(lab1, lab2, expected):
    assert lab_ciede2000(lab1, lab2) == pytest.approx(expected, abs=1e-4)


def test_oklch_round_trip_and_grey_under_simulation():
    for rgb in ((222, 213, 188), (153, 45, 40), (0, 0, 0), (255, 255, 255)):
        back = from_oklch(*oklch(rgb))
        assert max(abs(a - b) for a, b in zip(rgb, back, strict=True)) <= 1
    for vision in VISIONS:
        assert max(abs(v - 128) for v in simulate((128, 128, 128), vision)) <= 1


def test_every_named_structure_has_its_own_entry():
    missing = sorted(k for k in NAMES if base_key(k) not in STRUCTURES)
    assert not missing
    assert {v["system"] for v in STRUCTURES.values()} <= set(ANATOMY["systems"])


def test_every_entry_belongs_to_a_named_structure():
    assert set(STRUCTURES) <= {base_key(k) for k in NAMES}


def test_only_a_structure_that_encloses_another_is_drawn_translucent():
    translucent = {k: v["opacity"] for k, v in STRUCTURES.items() if "opacity" in v}
    assert set(translucent) == {"spinal_canal"}  # the cord lies inside it
    assert all(0.2 <= value < 1 for value in translucent.values())


def test_left_and_right_share_a_colour():
    pairs = [(k, k.replace("left", "right")) for k in NAMES if "left" in k.split("_")]
    pairs = [(a, b) for a, b in pairs if b in NAMES]
    assert len(pairs) > 20
    for left, right in pairs:
        assert colour_for(left, NAMES[left]["group"]) == colour_for(right, NAMES[right]["group"])


def test_colour_for_does_not_depend_on_the_group_of_a_known_key():
    assert colour_for("liver", "organ") == colour_for("liver", None) == _colour("liver")


def test_unknown_keys_fall_back_by_group():
    systems = {k: from_hex(v["colour"]) for k, v in ANATOMY["systems"].items()}
    assert colour_for("tibia_left", "bone") == systems["bone"]
    assert colour_for("renal_artery_left", "vessel") == systems["artery"]
    assert colour_for("azygos_vein", "vessel") == systems["vein"]
    # A vessel of unknown kind is not drawn as an artery or a vein.
    assert colour_for("some_vessel", "vessel") == systems["other"]
    assert colour_for("something", None) == systems["other"]
    assert colour_for("block", "phantom") == systems["other"]
    assert system_of("spinal_cord", "nerve") == "nervous"


def test_extra_members_of_a_series_keep_alternating():
    assert colour_for("vertebrae_L6", "bone") == _colour("vertebrae_L4") != _colour("vertebrae_L5")
    assert colour_for("rib_left_13", "bone") == _colour("rib_11") != _colour("rib_12")


def test_colours_are_integers_0_to_255():
    for key, name in NAMES.items():
        colour = colour_for(key, name["group"])
        assert len(colour) == 3
        assert all(isinstance(v, int) and 0 <= v <= 255 for v in colour)


def test_any_two_structures_of_different_systems_stay_apart():
    """Every structure against every structure of another system, not only the system colours."""
    entries = [(k, v["system"], from_hex(v["colour"])) for k, v in STRUCTURES.items()]
    entries += [(f"system:{k}", k, from_hex(v["colour"])) for k, v in ANATOMY["systems"].items()]
    distances = [
        (worst_separation(ca, cb), a, b)
        for (a, sa, ca), (b, sb, cb) in combinations(entries, 2)
        if sa != sb
    ]
    assert min(distances)[0][0] >= BETWEEN_SYSTEMS, min(distances)


@pytest.mark.parametrize(("a", "b"), NEIGHBOURS)
def test_neighbours_within_a_system_can_be_told_apart(a, b):
    distance, vision = worst_separation(_colour(a), _colour(b))
    assert distance >= BETWEEN_NEIGHBOURS, vision


def test_alternation_is_controlled_not_garish():
    for a, b in ((1, 2), (2, 3)):
        assert ciede2000(_colour(f"vertebrae_L{a}"), _colour(f"vertebrae_L{b}")) < 12


def test_the_look_is_muted():
    """No colour near the edge of sRGB. The pure red of a display has a chroma of 0.26."""
    for key, entry in STRUCTURES.items():
        assert oklch(from_hex(entry["colour"]))[1] <= 0.155, key


def test_hue_families_follow_the_conventions():
    def hues(system: str) -> list[float]:
        return [oklch(from_hex(v["colour"]))[2] for v in STRUCTURES.values() if v["system"] == system]

    assert all(10 <= h <= 35 for h in hues("artery"))
    assert all(245 <= h <= 285 for h in hues("vein"))
    bones = [oklch(from_hex(v["colour"])) for v in STRUCTURES.values() if v["system"] == "bone"]
    assert all(lightness >= 0.78 and chroma <= 0.06 for lightness, chroma, _ in bones)


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_structures_show_against_the_scene_background(theme):
    scene = load_tokens()["scene"]
    background = from_hex(scene["background"][theme])
    for key, entry in STRUCTURES.items():
        assert oklab_distance(from_hex(entry["colour"]), background) >= 0.04, key
    # Ivory on a light background cannot reach 3:1 by itself; the edge line does.
    assert contrast_ratio(from_hex(scene["edge"][theme]), background) >= 3.0
    assert contrast_ratio(from_hex(scene["ink"][theme]), background) >= 7.0
