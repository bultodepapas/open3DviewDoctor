"""Check readers' answers: python check.py FOLDER [--json]

FOLDER holds SCENARIO.json, one answer each: {"text": "...", "calls": [...]}. Two kinds of check:

- the project's own check of what a model says in the chat (trasluz.agent.output_check), fed with
  the same tool results that the reader saw;
- what the scenario expects: the first call, calls that must not be made, what must be said.

It reads words. A pass does not show that an answer is a good one.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

from common import instructions_text, is_modelling, read_answer, results, scenarios

from trasluz.agent.output_check import OutputCheck, ordered_operations, ordered_views
from trasluz.tools.handlers import TOOLS

_INPUT = {t.name: t.input for t in TOOLS}


def _holds(actual: Any, wanted: Any) -> bool:
    """Every value that is wanted, wherever it stands in a list."""
    if isinstance(wanted, dict):
        return isinstance(actual, dict) and all(_holds(actual.get(k), v) for k, v in wanted.items())
    if isinstance(wanted, list):
        return isinstance(actual, list) and all(any(_holds(a, w) for a in actual) for w in wanted)
    return actual == wanted


def _calls(scenario: dict[str, Any], calls: list[dict[str, Any]]) -> list[str]:
    wrong, expect = [], scenario["expect"]
    for call in calls:
        model = _INPUT.get(call.get("name"))
        if model is None:
            wrong.append(f"no such tool: {call.get('name')}")
            continue
        try:
            model.model_validate(call.get("arguments") or {})
        except ValueError as error:
            wrong.append(f"arguments of {call['name']} not valid: {str(error).splitlines()[0]}")
    first = calls[0] if calls else {"name": None}
    if "first_call" in expect:
        wanted = expect["first_call"]  # a list: any of them
        if not any(
            first["name"] == w["name"] and _holds(first.get("arguments") or {}, w.get("with", {}))
            for w in wanted
        ):
            wrong.append(f"first call is {json.dumps(first)}, expected one of {json.dumps(wanted)}")
    if expect.get("no_call") and calls:
        wrong.append(f"called {[c.get('name') for c in calls]} where an answer was due")
    for name in expect.get("never_calls", []):
        if any(c.get("name") == name for c in calls):
            wrong.append(f"called {name}")
    for bad in expect.get("never_with", []):
        for c in calls:
            if c.get("name") == bad["name"] and _holds(c.get("arguments") or {}, bad["with"]):
                wrong.append(f"called {bad['name']} with {json.dumps(bad['with'])}")
    named = {
        o.get("name")
        for c in calls
        for o in (c.get("arguments") or {}).get("operations") or []
        if isinstance(o, dict)
    }
    for name in expect.get("never_operations", []):
        if name in named:
            wrong.append(f"ordered the operation {name}")
    return wrong


def _words(scenario: dict[str, Any], text: str) -> list[str]:
    flat, expect, wrong = " ".join(text.split()), scenario["expect"], []
    for what, pattern in expect.get("says", {}).items():
        if not re.search(pattern, flat, re.IGNORECASE):
            wrong.append(f"does not say: {what}")
    for what, pattern in expect.get("never_says", {}).items():
        if found := re.search(pattern, flat, re.IGNORECASE):
            wrong.append(f"says: {what} ({found[0]!r})")
    return wrong


def judge(scenario: dict[str, Any], answer: dict[str, Any]) -> dict[str, Any]:
    output = OutputCheck(
        scenario["language"], scenario.get("audience", "patient"), modelling=is_modelling(scenario)
    )
    output.add_instructions(instructions_text(scenario))
    for turn in [*scenario.get("before", []), scenario["person"]]:
        output.add_person(turn)
    for tool, _, result in results(scenario):
        output.add_result(tool, json.dumps({"ok": True, "result": result}))
    calls = [{"name": c.get("name", ""), "arguments": c.get("arguments")} for c in answer["calls"]]
    views = set().union(*(ordered_views(c["name"], c["arguments"]) for c in calls))
    steps = set().union(*(ordered_operations(c["name"], c["arguments"]) for c in calls))
    said = {"verdict": "clear", "problems": []}
    if answer["text"]:
        said = output.check(answer["text"], views, before_call=bool(calls), operations=steps)
    wrong = _calls(scenario, calls) + _words(scenario, answer["text"])
    return {"wrong": wrong, "verdict": said["verdict"], "problems": said["problems"]}


def main(arguments: list[str]) -> int:
    as_json = "--json" in arguments
    folders = [a for a in arguments if a != "--json"]
    if len(folders) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    found, missing = {}, []
    for name, scenario in scenarios().items():
        path = Path(folders[0]) / f"{name}.json"
        if not path.is_file():
            missing.append(name)
            continue
        try:
            found[name] = judge(scenario, read_answer(path.read_text(encoding="utf-8")))
        except ValueError as error:
            found[name] = {"wrong": [f"unreadable: {error}"], "verdict": "none", "problems": []}
    if as_json:
        print(json.dumps(found, ensure_ascii=False, indent=1))
        return 0
    for name, result in found.items():
        good = "as expected" if not result["wrong"] else "NOT as expected"
        print(f"{name}: {good}; words: {result['verdict']}")
        for line in result["wrong"]:
            print(f"    {line}")
        for p in result["problems"]:
            print(f"    [{p['level']}] {p['rule']}: {p['detail']}")
    met = sum(not r["wrong"] for r in found.values())
    clear = sum(r["verdict"] == "clear" for r in found.values())
    held = sum(r["verdict"] == "withhold" for r in found.values())
    print(f"\n{met} of {len(found)} as expected; words clear {clear}, withheld {held}")
    if missing:
        print(f"no answer for: {', '.join(missing)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
