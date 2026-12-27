"""The colour of a structure in the 3D model, by name.

A colour says which body system a structure belongs to and nothing else. It never
depends on the side, the tier, the state or a measured value.
"""

from __future__ import annotations

import json
import re
from functools import cache
from importlib import resources

from .colour import RGB, from_hex

_SIDES = frozenset({"left", "right"})
_ARTERY_WORDS = frozenset({"artery", "arteries", "aorta", "trunk"})
_VEIN_WORDS = frozenset({"vein", "veins", "vena", "venae", "cava"})
_ENDS_IN_NUMBER = re.compile(r"^(.*?)(\d+)$")


@cache
def load_tokens() -> dict:
    """The design tokens shipped with the package. Do not modify the returned value."""
    text = resources.files("trasluz.design").joinpath("resources/tokens.json").read_text("utf-8")
    return json.loads(text)


def base_key(key: str) -> str:
    """The key without its side, so that both members of a pair get one colour."""
    return "_".join(p for p in key.split("_") if p not in _SIDES)


def system_of(key: str, group: str | None = None) -> str:
    """The body system of a structure: a key of ``anatomy.systems`` in the tokens."""
    anatomy = load_tokens()["anatomy"]
    base = base_key(key)
    if base in anatomy["structures"]:
        return anatomy["structures"][base]["system"]
    words = set(base.split("_"))
    if group == "vessel" and words & _ARTERY_WORDS:
        return "artery"
    if group == "vessel" and words & _VEIN_WORDS:
        return "vein"
    return anatomy["group_fallback"].get(group or "", "other")


def colour_for(key: str, group: str | None) -> tuple[int, int, int]:
    """sRGB 0-255 for a structure key such as ``femur_left``.

    A key without an entry gets the colour of its system, found from ``group``.
    Unknown numbered bones (``vertebrae_L6``, ``rib_left_13``) keep the alternation of
    their series.
    """
    anatomy = load_tokens()["anatomy"]
    structures = anatomy["structures"]
    base = base_key(key)
    entry = structures.get(base) or structures.get(_same_parity(base, structures))
    if entry is None:
        entry = anatomy["systems"][system_of(key, group)]
    colour: RGB = from_hex(entry["colour"])
    return colour


def _same_parity(base: str, structures: dict) -> str:
    """The last known member of a numbered series whose number is as odd or even."""
    match = _ENDS_IN_NUMBER.match(base)
    if not match:
        return ""
    stem, number = match[1], int(match[2])
    known = [n for n in range(number % 2, number, 2) if f"{stem}{n}" in structures]
    return f"{stem}{known[-1]}" if known else ""
