"""Working instructions for an AI agent, chosen by rules from technical facts.

The instructions are the Markdown files under ``skills/`` at the repository root. This package
holds a generated copy, the rules that pick among them, and the text for providers that have no
notion of a skill. See docs/skills.md.
"""

from .facts import KINDS, PARTS, REGIONS, Part, Region, SkillFacts, facts_from_records
from .library import ALWAYS, CORE, Skill, list_skills, load_skill, system_prompt
from .select import LAYERS, Identified, identify, select_skills

__all__ = [
    "ALWAYS",
    "CORE",
    "KINDS",
    "LAYERS",
    "PARTS",
    "REGIONS",
    "Identified",
    "Part",
    "Region",
    "Skill",
    "SkillFacts",
    "facts_from_records",
    "identify",
    "list_skills",
    "load_skill",
    "select_skills",
    "system_prompt",
]
