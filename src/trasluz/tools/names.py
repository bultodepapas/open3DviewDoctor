"""Only approved structure names reach an agent.

A structure table can come from a file, so its names are not trusted: a name is looked up by the
structure's key, and a key without an approved name becomes "unnamed structure".
"""

from __future__ import annotations

import json
import re
from functools import cache
from importlib import resources

from trasluz.core.report import FidelityReport

from .wording import has_own, own

#: Keys that the generators in ``trasluz.phantoms`` and the demo workspace use.
_PHANTOM_KEY = re.compile(
    r"block|marker_(right|anterior|superior)|sphere|cube|core|shell_\d{1,2}"
    r"|(plate|tube)_\d{1,3}(\.\d{1,3})?mm"
)
UNNAMED = ("Unnamed structure", "unnamed structure", "estructura sin nombre")


@cache
def _table() -> dict[str, dict[str, str]]:
    path = resources.files("trasluz.segment").joinpath("resources/structure_names.json")
    return json.loads(path.read_text(encoding="utf-8"))["names"]


def approved_names(key: str) -> tuple[str, str, str]:
    """Clinical, English and Spanish name for a structure key."""
    if key in _table():
        entry = _table()[key]
        return entry["clinical_name"], entry["name_en"], entry["name_es"]
    if _PHANTOM_KEY.fullmatch(key):
        plain = re.sub(r"[_.]", " ", key)
        name = own("phantom", key) if has_own("phantom", key) else {"en": plain, "es": plain}
        return f"phantom {plain}", name["en"], name["es"]
    return UNNAMED


def approved_key(key: str) -> str | None:
    """The key itself, if it is one of the project's. Any other could be text from a file."""
    return key if approved_names(key) != UNNAMED else None


def with_approved_names(report: FidelityReport) -> FidelityReport:
    """A copy whose names come from the approved list. Nothing else changes."""
    structures = []
    for s in report.structures:
        clinical, en, es = approved_names(s.key)
        structures.append(
            s.model_copy(update={"clinical_name": clinical, "name_en": en, "name_es": es})
        )
    return report.model_copy(update={"structures": structures})
