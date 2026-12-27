"""An MCP server over stdio: ``python -m trasluz.tools.mcp --workspace DIR``.

Uses the official ``mcp`` package (MIT), an optional dependency. The protocol changed shape in
its revision of 2026-07-28 (no handshake); the package speaks that revision and the older ones.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from trasluz import __version__

from .handlers import INSTRUCTIONS
from .registry import Registry
from .schemas import json_schema
from .workspace import FileApprovals, Workspace

#: Clients give up on a call after a while, so a long build answers "running" before that.
DEFAULT_WAIT_S = 45.0
MISSING = (
    "The MCP server needs the optional package 'mcp' (MIT licence): pip install 'mcp>=2.4,<3'. "
    "Without it, use 'python -m trasluz.tools.call'."
)


def build_server(registry: Registry) -> Any:
    import anyio
    from mcp import types
    from mcp.server.lowlevel import Server
    from mcp.shared.exceptions import MCPError

    async def list_tools(_ctx: Any, _params: Any) -> Any:
        return types.ListToolsResult(
            tools=[
                types.Tool(
                    name=t.name,
                    description=t.description,
                    input_schema=json_schema(t.input, "validation"),
                    output_schema=json_schema(t.output, "serialization"),
                    annotations=types.ToolAnnotations(
                        read_only_hint=t.read_only, destructive_hint=False, open_world_hint=False
                    ),
                )
                for t in registry.specs()
            ]
        )

    async def call_tool(_ctx: Any, params: Any) -> Any:
        # In a thread: a build blocks for a long time and the server must keep answering.
        envelope = await anyio.to_thread.run_sync(registry.call, params.name, params.arguments)
        if envelope["ok"]:
            result = envelope["result"]
            text = json.dumps(result, ensure_ascii=False, separators=(",", ":"))
            return types.CallToolResult(
                content=[types.TextContent(type="text", text=text)], structured_content=result
            )
        error = envelope["error"]
        if error["code"] == "unknown_tool":
            names = ", ".join(error["details"]["tools"])
            raise MCPError(
                types.INVALID_PARAMS, f"There is no tool with this name. The tools are: {names}."
            )
        text = json.dumps({"error": error}, ensure_ascii=False, separators=(",", ":"))
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=text)], is_error=True
        )

    return Server(
        "trasluz",
        version=__version__,
        instructions=INSTRUCTIONS,
        on_list_tools=list_tools,
        on_call_tool=call_tool,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m trasluz.tools.mcp", description=__doc__)
    parser.add_argument("--workspace", required=True, metavar="DIR")
    parser.add_argument("--caller", default="mcp", help="label for the audit log")
    parser.add_argument(
        "--build-wait",
        type=float,
        default=DEFAULT_WAIT_S,
        metavar="SECONDS",
        help="how long build_model waits before it answers 'running'",
    )
    args = parser.parse_args(argv)
    try:
        import anyio
        from mcp.server.stdio import stdio_server
    except ImportError:
        print(MISSING, file=sys.stderr)
        return 1
    try:
        workspace = Workspace(args.workspace)
        registry = Registry(
            workspace,
            caller=args.caller,
            approver=FileApprovals(workspace),
            build_wait_s=args.build_wait,
        )
    except (OSError, ValueError) as error:
        print(f"cannot open the workspace: {error}", file=sys.stderr)
        return 1
    server = build_server(registry)

    async def serve() -> None:
        async with stdio_server() as (reader, writer):
            await server.run(reader, writer, server.create_initialization_options())

    anyio.run(serve)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
