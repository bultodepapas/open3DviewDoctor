"""Copy every skill into the Python package, so that an installed package has them too.

    python skills/build.py           write the copies
    python skills/build.py --check   exit 1 if a copy is missing, out of date or left over

Standard library only. ``skills/<name>/SKILL.md`` is the source; the copies are not edited.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
COPIES = HERE.parent / "src/trasluz/skills/resources"


def stale() -> tuple[list[str], list[str]]:
    """Names whose copy must be written, and names whose copy must go."""
    wanted = {p.parent.name: p.read_bytes() for p in HERE.glob("*/SKILL.md")}
    present = {p.parent.name: p.read_bytes() for p in COPIES.glob("*/SKILL.md")}
    return (
        sorted(n for n, text in wanted.items() if present.get(n) != text),
        sorted(present.keys() - wanted.keys()),
    )


def main() -> int:
    changed, left_over = stale()
    if "--check" in sys.argv[1:]:
        for name in changed + left_over:
            print(f"out of date: {name}", file=sys.stderr)
        return 1 if changed or left_over else 0
    for name in changed:
        (COPIES / name).mkdir(parents=True, exist_ok=True)
        shutil.copyfile(HERE / name / "SKILL.md", COPIES / name / "SKILL.md")
        print(f"wrote {name}")
    for name in left_over:
        shutil.rmtree(COPIES / name)
        print(f"removed {name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
