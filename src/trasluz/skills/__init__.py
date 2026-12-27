"""Working instructions for an AI agent, chosen by rules from technical facts.

The instructions are the Markdown files under ``skills/`` at the repository root. This package
holds a generated copy, the rules that pick among them, and the text for providers that have no
notion of a skill. See docs/skills.md.
"""

from .facts import KINDS, REGIONS, Region, SkillFacts, facts_from_records
from .library import CORE, Skill, list_skills, load_skill, system_prompt
from .select import select_skills

__all__ = [
    "CORE",
    "KINDS",
    "REGIONS",
    "Region",
    "Skill",
    "SkillFacts",
    "facts_from_records",
    "list_skills",
    "load_skill",
    "select_skills",
    "system_prompt",
]
