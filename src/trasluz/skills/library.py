"""Read the skills that ship with the package.

``resources/`` is a copy of the ``SKILL.md`` files under ``skills/``, written by
``skills/build.py``; a test fails when the two differ. Edit the originals.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from functools import cache
from importlib import resources

#: Always in force, whatever else is loaded.
CORE = "core-rules"
#: The first thing an agent reads about a study: how to learn what it is, and which skills follow.
IDENTIFY = "identify-study"
ALWAYS = (CORE, IDENTIFY)
_FRONTMATTER = re.compile(r"---\n(.*?)\n---\n+(.*)", re.DOTALL)


@dataclass(frozen=True)
class Skill:
    name: str
    description: str
    instructions: str


def parse(text: str) -> Skill:
    """Split a ``SKILL.md`` into its header and its instructions.

    The header is limited to ``key: value`` lines, which are valid YAML and need no YAML reader.
    """
    match = _FRONTMATTER.fullmatch(text)
    if match is None:
        raise ValueError("a skill starts with a header between two lines of '---'")
    fields: dict[str, str] = {}
    for line in match.group(1).splitlines():
        key, separator, value = line.partition(": ")
        if not separator or not value.strip() or key in fields:
            raise ValueError(f"not a 'key: value' line, or given twice: {line!r}")
        fields[key] = value.strip()
    return Skill(fields["name"], fields["description"], match.group(2).strip())


@cache
def _skills() -> dict[str, Skill]:
    folders = resources.files(__package__).joinpath("resources").iterdir()
    found = [
        parse(f.joinpath("SKILL.md").read_text(encoding="utf-8")) for f in folders if f.is_dir()
    ]
    return {s.name: s for s in sorted(found, key=lambda s: s.name)}


def list_skills() -> list[Skill]:
    """Every skill, by name."""
    return list(_skills().values())


def load_skill(name: str) -> str:
    """The instructions of one skill, without the header. ``KeyError`` for an unknown name."""
    return _skills()[name].instructions


def system_prompt(names: Iterable[str]) -> str:
    """The named skills as one text, for a provider without skill support.

    The core rules come first even if they were not named: nothing else is meant to work
    without them.
    """
    ordered = dict.fromkeys([CORE, *names])
    return "\n\n".join(f'<skill name="{n}">\n{load_skill(n)}\n</skill>' for n in ordered) + "\n"
