"""Ready text in English and Spanish for every code this stage writes. Awaiting review."""

from __future__ import annotations

import json
from functools import cache
from importlib import resources

Text = dict[str, str]


@cache
def _load() -> dict[str, dict[str, Text]]:
    path = resources.files(__package__).joinpath("resources/phrases.json")
    return json.loads(path.read_text(encoding="utf-8"))


def say(section: str, code: str) -> Text:
    """``KeyError`` for a code without a sentence: a code must never stand alone."""
    return dict(_load()[section][code])


def codes(section: str) -> list[str]:
    return list(_load()[section])
