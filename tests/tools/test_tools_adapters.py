"""The definitions sent to providers, and the MCP server as a real subprocess.

Shapes checked on 2026-12-26 against the pages named in ``trasluz.tools.adapters`` and
https://modelcontextprotocol.io/specification/2026-07-28/server/tools
"""

import json
import re
import subprocess
import sys

import pytest
from tools_helpers import ok

from trasluz.tools import (
    TOOLS,
    anthropic_result,
    anthropic_tools,
    openai_result,
    openai_tools,
)
from trasluz.tools.schemas import json_schema

#: ``get_skills`` depends on an optional package.
OFFERED = [t.name for t in TOOLS if t.available()]


def test_schemas_are_valid_and_refuse_unknown_fields():
    jsonschema = pytest.importorskip("jsonschema")
    for t in TOOLS:
        for model, mode in ((t.input, "validation"), (t.output, "serialization")):
            schema = json_schema(model, mode)
            jsonschema.Draft202012Validator.check_schema(schema)
            assert schema["type"] == "object"
        assert json_schema(t.input, "validation")["additionalProperties"] is False


def test_results_fit_their_output_schema(built):
    jsonschema = pytest.importorskip("jsonschema")
    registry, (complete, _) = built
    calls = {
        "list_studies": {},
        "get_report": {"report_id": complete["report_id"]},
        "get_report_text": {
            "report_id": complete["report_id"],
            "language": "en",
            "audience": "patient",
        },
        "render_view": {"report_id": complete["report_id"], "preset": "standard"},
        "render_context": {"report_id": complete["report_id"], "views": ["left"], "focus": ["s2"]},
        "render_turntable": {"report_id": complete["report_id"]},
        "explain_request": {"report_id": complete["report_id"], "audience": "patient"},
    }
    for t in TOOLS:
        if t.name in calls:
            result = ok(registry.call(t.name, calls[t.name]))
            jsonschema.validate(result, json_schema(t.output, "serialization"))


def test_anthropic_shape(built):
    registry, _ = built
    tools = anthropic_tools(registry)
    assert [t["name"] for t in tools] == OFFERED
    for t in tools:
        assert set(t) == {"name", "description", "input_schema"}
        assert re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", t["name"])
        assert t["input_schema"]["type"] == "object"
        assert t["description"].count(". ") >= 2  # "at least 3-4 sentences"
    json.dumps(tools)
    good = anthropic_result("toolu_1", registry.dispatch("list_studies", "{}"))
    bad = anthropic_result("toolu_2", registry.dispatch("list_series", "{}"))
    assert set(good) == {"type", "tool_use_id", "content", "is_error"}
    assert (good["type"], good["is_error"], bad["is_error"]) == ("tool_result", False, True)


def test_openai_shape(built):
    registry, _ = built
    tools = openai_tools(registry)
    for t in tools:
        assert set(t) == {"type", "function"} and t["type"] == "function"
        assert set(t["function"]) == {"name", "description", "parameters"}
        assert re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", t["function"]["name"])
    message = openai_result("call_1", registry.dispatch("list_studies", ""))
    assert set(message) == {"role", "tool_call_id", "content"} and message["role"] == "tool"
    assert json.loads(message["content"])["ok"]


def _run(module, *args, text=None):
    return subprocess.run(
        [sys.executable, "-m", f"trasluz.tools.{module}", *map(str, args)],
        check=False,
        input=text,
        capture_output=True,
        text=True,
        timeout=120,
    )


def test_shell_entry_points(tmp_path):
    root = tmp_path / "demo"
    assert _run("admin", "demo", root, "--ask").returncode == 0
    listing = _run("call", "--workspace", root, "--list")
    assert all(f"## {name}" in listing.stdout for name in OFFERED)
    done = _run("call", "--workspace", root, "list_studies")
    study = json.loads(done.stdout)["result"]["studies"][0]["study_id"]
    args = json.dumps({"study_id": study})
    denied = _run("call", "--workspace", root, "build_model", args)
    assert denied.returncode == 1
    approval_id = json.loads(denied.stdout)["error"]["details"]["approval_id"]
    assert approval_id in _run("admin", "pending", root).stdout
    assert _run("admin", "approve", root, approval_id).returncode == 0
    built = _run("call", "--workspace", root, "build_model", "-", text=args)
    assert json.loads(built.stdout)["result"]["status"] == "complete"
    assert _run("call", "--workspace", tmp_path / "none", "list_studies").returncode == 2


class _Client:
    """The older, handshake-based protocol by hand, so that the server is tested from outside."""

    def __init__(self, root):
        self.process = subprocess.Popen(
            [sys.executable, "-m", "trasluz.tools.mcp", "--workspace", str(root)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.next_id = 0

    def send(self, message):
        self.process.stdin.write(json.dumps({"jsonrpc": "2.0", **message}) + "\n")
        self.process.stdin.flush()

    def ask(self, method, params):
        self.next_id += 1
        self.send({"id": self.next_id, "method": method, "params": params})
        line = self.process.stdout.readline()
        assert line, self.process.stderr.read()
        answer = json.loads(line)
        assert answer["id"] == self.next_id
        return answer


def test_mcp_server_over_stdio(tmp_path):
    pytest.importorskip("mcp")
    root = tmp_path / "demo"
    assert _run("admin", "demo", root).returncode == 0
    client = _Client(root)
    try:
        hello = client.ask(
            "initialize",
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "test", "version": "0"},
            },
        )["result"]
        assert hello["serverInfo"]["name"] == "trasluz"
        assert "tools" in hello["capabilities"]
        assert "Never add, estimate, compare or correct a number" in hello["instructions"]
        client.send({"method": "notifications/initialized"})

        tools = client.ask("tools/list", {})["result"]["tools"]
        assert [t["name"] for t in tools] == OFFERED
        assert all({"description", "inputSchema", "outputSchema"} <= set(t) for t in tools)

        def call(name, arguments):
            return client.ask("tools/call", {"name": name, "arguments": arguments})

        listed = call("list_studies", {})["result"]
        assert listed["structuredContent"] == json.loads(listed["content"][0]["text"])
        study = listed["structuredContent"]["studies"][0]["study_id"]
        built = call("build_model", {"study_id": study})["result"]["structuredContent"]
        assert built["status"] == "complete"
        refused = call("get_report", {"report_id": "rp_" + "0" * 16})["result"]
        assert refused["isError"] is True
        assert json.loads(refused["content"][0]["text"])["error"]["code"] == "unknown_id"
        unknown = call("run_shell", {})["error"]
        assert unknown["code"] == -32602 and "get_report_text" in unknown["message"]
    finally:
        client.process.stdin.close()
        assert client.process.wait(timeout=30) == 0
    records = (root / "private" / "audit.jsonl").read_text().splitlines()
    assert {json.loads(r)["caller"] for r in records} == {"mcp"}


def test_the_mcp_server_says_what_is_missing(tmp_path):
    """With the optional package hidden, the message names it and nothing else breaks."""
    program = (
        "import sys; sys.modules['mcp'] = None\n"
        "from trasluz.tools.mcp import main\n"
        f"sys.exit(main(['--workspace', {str(tmp_path)!r}]))"
    )
    run = subprocess.run(
        [sys.executable, "-c", program], check=False, capture_output=True, text=True, timeout=60
    )
    assert run.returncode == 1
    assert "pip install 'mcp" in run.stderr
