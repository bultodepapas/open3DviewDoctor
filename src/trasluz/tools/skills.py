"""The seam to ``trasluz.skills``: working instructions chosen by technical facts.

The package is optional and written elsewhere. It is looked up when a tool list is asked for, never
when this module is imported. While it is absent or incomplete, ``get_skills`` does not exist.
"""

from __future__ import annotations

import hashlib
import importlib
import re
from types import ModuleType
from typing import Any

from .pictures import studio_present
from .workspace import Session

PACKAGE = "trasluz.skills"
#: The part of a skill for a reader without the render tools.
_WITHOUT_TOOLS = re.compile(r"^## Without the render tools.*?(?=^## |\Z)", re.MULTILINE | re.DOTALL)
#: What this module uses of the package.
NEEDED = ("CORE", "SkillFacts", "facts_from_records", "identify", "load_skill", "select_skills")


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
    return [(name, _for_these_tools(package.load_skill(name))) for name in names]


def _for_these_tools(text: str) -> str:
    """Without the part on writing a job file by hand, where there are tools for it."""
    return _WITHOUT_TOOLS.sub("", text).rstrip() if studio_present() else text


def mark_sent(session: Session, names: list[str]) -> None:
    """Note skills that the session's reader was given in another way, such as a system prompt."""
    for name, text in _load(names):
        session.first_time(sent_key(name, text))


def sent_key(name: str, text: str) -> str:
    """Under which a session notes that it was given this text of a skill."""
    return f"skill/{name}/{hashlib.sha256(text.encode()).hexdigest()}"


def given(session: Session) -> dict[str, str]:
    """The skills that reached the session's reader: name to sha256 of the text."""
    notes = [what.split("/") for what in session.sent if what.startswith("skill/")]
    return {name: sha for _, name, sha in notes}


def general(
    audience: str | None, studio: bool, modelling: str | None = None
) -> list[tuple[str, str]]:
    """What holds without a study: the core rules, and those for a reader or for pictures."""
    package = importlib.import_module(PACKAGE)
    names = list(package.ALWAYS)
    if audience is not None or studio or modelling:
        given = package.SkillFacts(audience=audience, studio=studio, modelling=modelling)
        chosen = package.select_skills(given)
        plain = set(package.select_skills(package.SkillFacts()))
        names += [n for n in chosen if n not in plain]
    return _load(names)


def select(study: Any, choice: Any, report: Any, **given: Any) -> list[tuple[str, str]]:
    """Name and instructions of each skill that applies, the core rules first. ``given`` is what
    ``facts_from_records`` takes by name: task, stack_id, region, audience, studio, modelling,
    seen_part."""
    return identify(study, choice, report, **given)[1]


def identify(
    study: Any, choice: Any, report: Any, **given: Any
) -> tuple[dict[str, Any], list[tuple[str, str]]]:
    """What the study is (kinds, parts and their sources, the skills by layer), and the skills."""
    package = importlib.import_module(PACKAGE)
    found = package.identify(package.facts_from_records(study, choice, report, **given))
    said = found.model_dump()
    said["layers"] = {layer: names for layer, names in said.pop("skills").items() if names}
    return said, _load(found.names())
