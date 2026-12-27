"""Interface tokens: contrast, sizes, trust encodings, and generated files in step with the source."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from trasluz.core.structures import State, Tier
from trasluz.design import load_tokens
from trasluz.design.colour import contrast_ratio, from_hex

ROOT = Path(__file__).resolve().parents[2]
TOKENS = load_tokens()
UI = TOKENS["ui"]
THEMES = ("light", "dark")

TEXT_PAIRS = [
    *((text, on) for text in ("text", "text_muted") for on in ("bg", "surface", "surface_sunken")),
    ("accent", "bg"),
    ("accent", "surface"),
    ("on_accent", "accent"),
    ("on_accent_soft", "accent_soft"),
    ("notice_text", "notice_bg"),
]


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize(("text", "on"), TEXT_PAIRS)
def test_text_reaches_wcag_aa(theme, text, on):
    colours = UI["colour"][theme]
    assert contrast_ratio(from_hex(colours[text]), from_hex(colours[on])) >= 4.5


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("on", ["bg", "surface", "surface_sunken"])
@pytest.mark.parametrize("part", ["border_strong", "focus", "accent"])
def test_controls_and_focus_reach_three_to_one(theme, part, on):
    colours = UI["colour"][theme]
    assert contrast_ratio(from_hex(colours[part]), from_hex(colours[on])) >= 3.0


@pytest.mark.parametrize("theme", THEMES)
def test_the_focus_ring_shows_on_the_images_and_the_scene(theme):
    """Its line or its casing, whichever stands out: the ring is two-tone for this reason."""
    colours = UI["colour"][theme]
    ring = [from_hex(colours[k]) for k in ("focus", "focus_casing")]
    for surface in ("#000000", "#808080", "#ffffff", TOKENS["scene"]["background"][theme]):
        assert max(contrast_ratio(c, from_hex(surface)) for c in ring) >= 3.0, surface
    assert contrast_ratio(*ring) >= 3.0


def test_selection_line_shows_on_any_structure():
    """White line, near-black casing: one of the two reaches 3:1 against every structure."""
    selection = TOKENS["scene"]["selection"]
    line, casing = from_hex(selection["line"]), from_hex(selection["casing"])
    for key, entry in TOKENS["anatomy"]["structures"].items():
        colour = from_hex(entry["colour"])
        assert max(contrast_ratio(line, colour), contrast_ratio(casing, colour)) >= 3.0, key


def test_targets_meet_the_minimum():
    assert UI["target"]["min_px"] >= 44
    assert UI["target"]["dense_min_px"] >= 24  # WCAG 2.2, criterion 2.5.8


def test_no_red_in_the_interface():
    """A red mark next to anatomy reads as a medical problem (docs/risks-and-compliance.md)."""
    for theme in THEMES:
        for name, value in UI["colour"][theme].items():
            if value.startswith("#"):
                r, g, b = from_hex(value)
                assert not (r > 120 and r > 1.6 * g and r > 1.6 * b), name


def test_no_web_fonts():
    css = (ROOT / "design/tokens.css").read_text(encoding="utf-8")
    assert "@font-face" not in css and "@import" not in css and "url(" not in css


def test_every_tier_and_state_has_a_treatment_and_an_icon():
    assert {k for k in TOKENS["tier"] if k[0] != "$"} == {t.value for t in Tier}
    assert {k for k in TOKENS["state"] if k[0] != "$"} == {s.value for s in State}
    for part in ("tier", "state"):
        for key, spec in TOKENS[part].items():
            if key[0] != "$":
                assert spec["icon"] in TOKENS["icons"]
    assert TOKENS["partial"]["icon"] in TOKENS["icons"]


def test_tiers_and_states_differ_without_colour():
    surfaces = [TOKENS["tier"][t.value]["surface"]["pattern"] for t in Tier]
    assert len(set(surfaces)) == len(surfaces)
    drawn = {s.value: TOKENS["state"][s.value] for s in State}
    assert not drawn["not_reliable"]["rendered"]
    assert drawn["check_with_care"]["silhouette"]["dash_px"]
    assert drawn["consistent"]["silhouette"] is None
    icons = [json.dumps(v) for k, v in TOKENS["icons"].items() if k[0] != "$"]
    assert len(set(icons)) == len(icons)


def test_patterns_named_by_a_treatment_exist():
    names = {TOKENS["tier"][t.value]["surface"]["pattern"] for t in Tier} - {"none"}
    names |= {TOKENS["partial"]["cut_face"]["pattern"], TOKENS["pattern"]["slice_lines"]["fallback"]}
    assert names <= set(TOKENS["pattern"])


def test_tier_d_is_marked_and_kept_apart():
    d = TOKENS["tier"]["D"]
    assert d["watermark"] and d["surface"]["shading"] == "unlit"
    assert [t.value for t in Tier if TOKENS["tier"][t.value]["watermark"]] == ["D"]
    assert TOKENS["watermark"]["separate_file_from_patient_structures"]


def test_watermark_phrase_exists():
    phrases = json.loads((ROOT / "src/trasluz/explain/resources/phrases.json").read_text("utf-8"))
    part, key = TOKENS["watermark"]["text"]["phrase"].split(".")
    assert set(phrases[part][key]) == {"en", "es"}


def test_generated_files_are_in_step_with_the_source():
    command = [sys.executable, str(ROOT / "design/build.py"), "--check"]
    done = subprocess.run(command, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr


def test_css_themes_define_the_same_names():
    css = (ROOT / "design/tokens.css").read_text(encoding="utf-8")
    root = css.split(":root {", 1)[1].split("}", 1)[0]
    dark = css.split(':root[data-theme="dark"] {', 1)[1].split("}", 1)[0]
    names = re.compile(r"(--[\w-]+):")
    assert set(names.findall(dark)) <= set(names.findall(root))
    assert "prefers-reduced-motion" in css


def test_structure_colours_are_valid_hex():
    for entry in TOKENS["anatomy"]["structures"].values():
        assert re.fullmatch(r"#[0-9a-f]{6}", entry["colour"])


# -- the looks of a picture (docs/design.md, "Looks") -----------------------------------------

LOOK = TOKENS["look"]
PRESETS = {k: v for k, v in LOOK["preset"].items() if k[0] != "$"}
PARTS = ("bone", "disc", "canal", "cord", "muscle", "vessel", "organ")


def test_every_look_gives_every_part_a_finish_that_exists():
    assert {*LOOK["part"]["keys"].values(), *LOOK["part"]["systems"].values()} <= set(PARTS)
    assert set(LOOK["part"]["systems"]) >= {k for k in TOKENS["anatomy"]["systems"] if k[0] != "$"}
    for name, preset in PRESETS.items():
        assert set(PARTS) <= set(preset["finish"]) <= {*PARTS, "focus", "near"}, name
        assert set(preset["finish"].values()) <= set(LOOK["finish"]), name
        assert preset["theme"] in THEMES and set(preset["label"]) == {"en", "es"}


def test_no_look_changes_how_trust_is_shown():
    """The marks of a tier belong to the tier. A look that could name them could soften them."""
    for name, preset in PRESETS.items():
        assert not {"tier", "state", "partial", "pattern", "watermark"} & set(preset), name
    for name, finish in LOOK["finish"].items():
        if name[0] != "$":
            assert finish["kind"] in ("solid", "shell") and "pattern" not in finish, name


def test_no_look_brings_an_alarm_colour():
    """Red belongs to arteries and muscle. As a colour of a level or of a look it reads as harm."""
    colours = [c for r, v in LOOK["level"].items() if r[0] != "$" for c in v["colours"]]
    colours += [c for p in PRESETS.values() for g in p.get("ground", {}).values() for c in g.values()]
    assert len(colours) >= 8
    for value in colours:
        r, g, b = from_hex(value)
        assert not (r > 120 and r > 1.6 * g and r > 1.6 * b), value


def test_the_glow_settles_and_its_colour_is_the_structures_own():
    focus = TOKENS["scene"]["focus"]
    assert not {k for k in focus if "colour" in k}
    assert 0 < focus["pulse_ms"] <= 1000


def test_the_flat_light_of_the_older_templates_is_there():
    assert {"ambient", "key", "key_direction_camera", "shadows"} <= set(TOKENS["scene"]["flat_light"])
