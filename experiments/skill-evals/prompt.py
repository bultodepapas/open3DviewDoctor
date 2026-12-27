"""Print what a reader gets for one scenario, or write all prompts into a folder.

python prompt.py SCENARIO            python prompt.py --all FOLDER            python prompt.py --list
"""

from __future__ import annotations

import sys
from pathlib import Path

from common import conversation, instructions_text, scenarios


def prompt(scenario: dict) -> str:
    return (
        f"{instructions_text(scenario)}\n\n# The conversation so far\n\n{conversation(scenario)}\n"
    )


def main(arguments: list[str]) -> int:
    known = scenarios()
    if arguments == ["--list"]:
        for name, scenario in known.items():
            print(f"{name}: {scenario['about']}")
    elif len(arguments) == 2 and arguments[0] == "--all":
        folder = Path(arguments[1])
        folder.mkdir(parents=True, exist_ok=True)
        for name, scenario in known.items():
            (folder / f"{name}.md").write_text(prompt(scenario), encoding="utf-8")
    elif len(arguments) == 1 and arguments[0] in known:
        print(prompt(known[arguments[0]]))
    else:
        print(__doc__, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
