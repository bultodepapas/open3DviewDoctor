"""What the tests of the tools share."""

import json

from trasluz.core.hashing import write_sidecar
from trasluz.core.report import FidelityReport
from trasluz.run import run_study
from trasluz.tools import Policy, Workspace, WorkspaceConfig
from trasluz.tools.admin import DEMO_APPROVED, save_config

OPEN = Policy(data_level="L1", data_classes=("synthetic",), preapproved=DEMO_APPROVED)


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


def edited(change):
    """A runner: the real pipeline, with a report that ``change`` has altered."""

    def runner(request):
        result = run_study(
            request.source, request.out_dir, labels_path=request.labels, table_path=request.table
        )
        report = FidelityReport.load(result.report_path)
        change(report)
        report.save(result.report_path)
        write_sidecar(result.report_path)
        return result

    return runner


def build(registry, **args):
    study = ok(registry.call("list_studies"))["studies"][0]["study_id"]
    return ok(registry.call("build_model", {"study_id": study, **args}))


def codes(items):
    return [x["code"] for x in items]
