"""What the tests of the agent loop share: a scripted provider and workspaces with phantoms."""

import json
import os

from trasluz.agent import ChatSession, ProviderConfig
from trasluz.agent.messages import Provider, Reply, ToolCall
from trasluz.agent.providers import make_provider
from trasluz.phantoms import chiral_block
from trasluz.tools import FileApprovals, Policy, Registry, Workspace, WorkspaceConfig
from trasluz.tools.admin import DEMO_APPROVED, add_phantom, save_config

KEY = "sk-canary-0f3b9c7e51d84a26"
OPEN = Policy(data_level="L1", data_classes=("synthetic",), preapproved=DEMO_APPROVED)
CLAUDE = ProviderConfig("anthropic", "claude-opus-5-6", api_key=KEY)


def workspace(root, policy=OPEN):
    entries = [add_phantom(root, "a", chiral_block())]
    save_config(root, WorkspaceConfig(policy=policy, studies=entries))
    return Workspace(root)


class Scripted:
    """Plays the model. Each step is a list of (tool, arguments), a text, a Reply, an exception,
    or a function from the decoded request to one of these. Bodies are the real adapter's."""

    def __init__(self, *steps, config=CLAUDE):
        self._real: Provider = make_provider(config)
        self.tool_format = self._real.tool_format
        self.steps = list(steps)
        self.bodies: list[bytes] = []
        self._n = 0

    def encode(self, request):
        return self._real.encode(request)

    def send(self, body):
        self.bodies.append(body)
        step = self.steps.pop(0)
        if callable(step):
            step = step(json.loads(body))
        if isinstance(step, Exception):
            raise step
        if isinstance(step, Reply):
            return step
        if isinstance(step, str):
            return Reply("answer", step, (), [{"type": "text", "text": step}], len(step))
        calls = []
        for name, arguments in step:
            self._n += 1
            calls.append(ToolCall(f"toolu_{self._n}", name, json.dumps(arguments)))
        native = [
            {"type": "tool_use", "id": c.id, "name": c.name, "input": json.loads(c.arguments)}
            for c in calls
        ]
        return Reply("tools", "", tuple(calls), native, 10)

    def requests(self):
        return [json.loads(b) for b in self.bodies]


def session(ws, *steps, approver=None, config=CLAUDE, registry=None, **options):
    client = Scripted(*steps, config=config)
    registry = registry or Registry(ws, caller="agent-test", approver=approver or FileApprovals(ws))
    return ChatSession(registry, config, client=client, **options), client


def run(events):
    """All events of a turn. Every one must survive JSON unchanged, and the last is ``done``."""
    found = list(events)
    for e in found:
        assert json.loads(json.dumps(e.data)) == e.data
    assert [e.kind for e in found].count("done") == 1 and found[-1].kind == "done"
    return found


def kinds(events):
    return [e.kind for e in events]


def only(events, kind):
    (found,) = [e for e in events if e.kind == kind]
    return found.data


def last_results(body):
    """The tool results in the last message of an Anthropic request, decoded, by call id."""
    return {
        b["tool_use_id"]: json.loads(b["content"])
        for b in body["messages"][-1]["content"]
        if b["type"] == "tool_result"
    }


def from_result(field, *path):
    """Arguments taken from the last tool result, as a model would copy an id."""

    def pick(body):
        (value,) = last_results(body).values()
        value = value["result"]
        for step in path:
            value = value[step]
        return value[field]

    return pick


def write_atomically(path, value):
    part = path.with_suffix(".part")
    part.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    os.replace(part, path)
