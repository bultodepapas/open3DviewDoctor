"""What the tests of the tools share."""

import json

from trasluz.tools import Policy, Workspace, WorkspaceConfig
from trasluz.tools.admin import save_config

OPEN = Policy(
    data_level="L1", data_classes=("synthetic",), preapproved=("build_model", "explain_request")
)


def make_workspace(root, entries, policy=OPEN):
    save_config(root, WorkspaceConfig(policy=policy, studies=entries))
    return Workspace(root)


def ok(answer):
    assert answer["ok"], answer
    return answer["result"]


def code(answer):
    assert not answer["ok"], answer
    return answer["error"]["code"]


def log(workspace):
    return [json.loads(x) for x in workspace.audit_path.read_text(encoding="utf-8").splitlines()]
