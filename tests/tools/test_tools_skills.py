"""The seam to the skills package: optional, and fed with what the run used."""

import subprocess
import sys
from types import SimpleNamespace

import pytest
from tools_helpers import OPEN, build, code, make_workspace, ok

from trasluz import skills as package
from trasluz.phantoms import chiral_block
from trasluz.tools import Policy, Registry, skills
from trasluz.tools.admin import add_phantom
from trasluz.tools.schemas import Region


def names(answer):
    return [s["name"] for s in ok(answer)["skills"]]


def test_the_core_rules_need_no_study_and_no_consent(tmp_path):
    entry = add_phantom(tmp_path, "a", chiral_block())
    registry = Registry(make_workspace(tmp_path, [entry], Policy()))
    answer = registry.call("get_skills")
    assert names(answer) == [package.CORE]
    assert ok(answer)["skills"][0]["instructions"] == package.load_skill(package.CORE)
    assert "studio-blender" in names(registry.call("get_skills", {"studio": True}))
    assert "explain-patient" in names(registry.call("get_skills", {"audience": "patient"}))
    study = ok(registry.call("list_studies"))["studies"][0]["study_id"]
    # Which skills fit a study is a fact about it.
    assert code(registry.call("get_skills", {"study_id": study})) == "not_permitted"


def test_a_study_adds_to_the_core_rules(built):
    registry, (complete, _) = built
    first, second = (s["study_id"] for s in ok(registry.call("list_studies"))["studies"])
    args = {"study_id": first, "report_id": complete["report_id"]}
    found = names(registry.call("get_skills", {**args, "studio": True, "audience": "clinician"}))
    assert found[0] == package.CORE
    assert {"studio-blender", "explain-clinician"} <= set(found)
    wrong = {"study_id": second, "report_id": complete["report_id"]}
    assert code(registry.call("get_skills", wrong)) == "unknown_id"
    assert code(registry.call("get_skills", {"region": "chest"})) == "invalid_arguments"
    assert code(registry.call("get_skills", {**args, "region": "left leg"})) == "invalid_arguments"


def test_the_stack_and_task_are_those_of_the_run(one_study, monkeypatch):
    registry = one_study()
    built = build(registry, stack_id="s01-1", task="total_mr")
    study = ok(registry.call("list_studies"))["studies"][0]["study_id"]
    seen, real = [], package.facts_from_records

    def spy(*args, **given):
        seen.append(given)
        return real(*args, **given)

    monkeypatch.setattr(package, "facts_from_records", spy)
    args = {"study_id": study, "report_id": built["report_id"], "region": "limb"}
    ok(registry.call("get_skills", args))
    assert (seen[0]["stack_id"], seen[0]["task"], seen[0]["region"]) == (
        "s01-1",
        "total_mr",
        "limb",
    )


def test_the_regions_are_those_of_the_package():
    assert Region.__args__ == package.REGIONS


@pytest.mark.parametrize("what", ["absent", "incomplete"])
def test_without_the_package_the_tool_does_not_exist(one_study, monkeypatch, what):
    def load(name):
        if what == "absent":
            raise ModuleNotFoundError(name)
        return SimpleNamespace(CORE="core-rules", load_skill=lambda _: "")

    monkeypatch.setattr(skills, "importlib", SimpleNamespace(import_module=load))
    registry = one_study(OPEN)
    assert "get_skills" not in [t.name for t in registry.specs()]
    answer = registry.call("get_skills")
    assert code(answer) == "unknown_tool" and "get_skills" not in str(answer["error"]["details"])


def test_importing_the_tools_does_not_import_the_package():
    program = "import sys, trasluz.tools; sys.exit('trasluz.skills' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", program], check=False).returncode == 0
