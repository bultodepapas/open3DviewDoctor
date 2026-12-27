"""The seam to ``trasluz.skills``: working instructions chosen by technical facts.

The package is optional and written elsewhere. It is looked up when a tool list is asked for, never
when this module is imported. While it is absent or incomplete, ``get_skills`` does not exist.
"""

from __future__ import annotations

import importlib
from types import ModuleType
from typing import Any

PACKAGE = "trasluz.skills"
#: What this module uses of the package.
NEEDED = ("CORE", "SkillFacts", "facts_from_records", "load_skill", "select_skills")


def _package() -> ModuleType | None:
    try:
        package = importlib.import_module(PACKAGE)
        package.load_skill(package.CORE)
    except Exception:  # noqa: BLE001 - whatever is wrong with it, the other tools must work
        return None
    return package if all(hasattr(package, name) for name in NEEDED) else None


def available() -> bool:
    return _package() is not None


def _load(names: list[str]) -> list[tuple[str, str]]:
    package = _package()
    if package is None:
        raise RuntimeError(f"{PACKAGE} is not available")
    return [(name, package.load_skill(name)) for name in names]


def general(audience: str | None, studio: bool) -> list[tuple[str, str]]:
    """What holds without a study: the core rules, and those for a reader or for pictures."""
    package = importlib.import_module(PACKAGE)
    names = [package.CORE]
    if audience is not None or studio:
        chosen = package.select_skills(package.SkillFacts(audience=audience, studio=studio))
        plain = set(package.select_skills(package.SkillFacts()))
        names += [n for n in chosen if n not in plain]
    return _load(names)


def select(study: Any, choice: Any, report: Any, **given: Any) -> list[tuple[str, str]]:
    """Name and instructions of each skill that applies, the core rules first. ``given`` is what
    ``facts_from_records`` takes by name: task, stack_id, region, audience, studio."""
    package = importlib.import_module(PACKAGE)
    return _load(package.select_skills(package.facts_from_records(study, choice, report, **given)))
