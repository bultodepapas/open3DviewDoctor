"""One tool call from a shell, without MCP.

    python -m trasluz.tools.call --workspace DIR --list
    python -m trasluz.tools.call --workspace DIR list_studies
    python -m trasluz.tools.call --workspace DIR list_series '{"study_id": "st_…"}'

Prints one JSON object. Ids and the call budget belong to a session, which is kept on disk under
its name, so calls with the same ``--session`` belong together. Exit codes: 0 the tool answered,
1 the tool gave an error code, 2 the command line or the workspace is wrong.
"""

from __future__ import annotations

import argparse
import json
import sys

from .handlers import INSTRUCTIONS
from .registry import Registry
from .schemas import json_schema
from .workspace import FileApprovals, Workspace


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m trasluz.tools.call",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("tool", nargs="?")
    parser.add_argument(
        "arguments", nargs="?", default="{}", help="one JSON object, or '-' for stdin"
    )
    parser.add_argument("--workspace", required=True, metavar="DIR")
    parser.add_argument("--session", default="shell")
    parser.add_argument("--caller", default="shell", help="label for the audit log")
    parser.add_argument("--list", action="store_true", help="print the rules and the tools")
    args = parser.parse_args(argv)
    if not args.list and args.tool is None:
        parser.error("name a tool, or use --list")
    try:
        workspace = Workspace(args.workspace)
        registry = Registry(
            workspace,
            session=workspace.session(args.session),
            caller=args.caller,
            approver=FileApprovals(workspace),
        )
    except (OSError, ValueError) as error:
        print(f"cannot open the workspace: {error}", file=sys.stderr)
        return 2
    if args.list:
        print(INSTRUCTIONS)
        for t in registry.specs():
            schema = json.dumps(json_schema(t.input, "validation"), ensure_ascii=False)
            print(f"\n## {t.name}\n{t.description}\nArguments: {schema}")
        return 0
    text = sys.stdin.read() if args.arguments == "-" else args.arguments
    answer = json.loads(registry.dispatch(args.tool, text))
    print(json.dumps(answer, ensure_ascii=False, indent=1))
    return 0 if answer["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
