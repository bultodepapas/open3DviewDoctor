"""Who made a version, and that every version handed in stays."""

from __future__ import annotations

import json
import shutil
import sys
from dataclasses import replace
from pathlib import Path

import pytest
from modeler_helpers import scene

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / n) for n in ("tools", "agent")]
from agent_helpers import KEY, Scripted, run
from tools_helpers import OPEN, build, make_workspace, ok

from trasluz import __version__, cli
from trasluz.agent import ChatSession, ProviderConfig
from trasluz.compare import NotComparable, as_table, compare_runs
from trasluz.modeler.merge import AGENT_RECORD, AgentModel
from trasluz.modeler.records import Worker
from trasluz.modeler.versions import (
    AGENT_FOLDER,
    HANDED_IN,
    VERSIONS_FOLDER,
    keep,
    reserve,
    versions,
)
from trasluz.skills import CORE
from trasluz.tools import Registry
from trasluz.tools.admin import add_phantom

TRUSTED = OPEN.model_copy(update={"preapproved": (*OPEN.preapproved, "model_submit"), "max_calls": 500})
REBUILD = [{"name": "rebuild"}, {"name": "restore_volume"}]


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    root = tmp_path_factory.mktemp("built") / "ws"
    root.mkdir()
    build(Registry(make_workspace(root, [add_phantom(root, "a", scene())], TRUSTED), caller="x"))
    return root


@pytest.fixture
def place(built, tmp_path):
    """A workspace with a finished run that no agent has touched."""
    from trasluz.tools import Workspace

    return Workspace(shutil.copytree(built, tmp_path / "ws"))


def run_folder(place):
    (found,) = place.root.glob("private/runs/*/out")
    return found


def worker(model, **more):
    return Worker(provider="anthropic", model=model, program_version="1", **more)


def caller(place, name, model=None):
    registry = Registry(place, session=place.session(name), caller=name)
    registry.session.worker = model and worker(model)
    return registry


def report(registry):
    return ok(registry.call("list_studies"))["studies"][0]["latest"]["report_id"]


def opened(registry):
    return ok(registry.call("model_open", {"report_id": report(registry)}))["workspace_id"]


def apply(registry, space, ids, operations):
    given = {"workspace_id": space, "structure_ids": ids, "operations": operations}
    return ok(registry.call("model_apply", given))


def submit(registry, space):
    return ok(registry.call("model_submit", {"workspace_id": space}))


def decide(registry, space, structure, decision, *reasons):
    said = {"structure_id": structure, "decision": decision, "reasons": list(reasons)}
    return registry.call("audit_decide", {"workspace_id": space, "decisions": [said]})


def look(registry):
    return ok(registry.call("audit_get", {"report_id": report(registry)}))["workspace_id"]


def test_two_models_on_one_run_leave_two_versions(place, capsys):
    out = run_folder(place)
    for name, model, ids in (("one", "model-a", ["s1"]), ("two", "model-b", ["s1", "s2"])):
        registry = caller(place, name, model)
        space = opened(registry)
        apply(registry, space, ids, REBUILD if name == "one" else [{"name": "fair"}])
        submit(registry, space)
    found = versions(out)
    assert list(found) == [1, 2]
    one, two = (AgentModel.load(f) for f in found.values())  # checks the hashes too
    assert [w.model for w in one.modellers] == ["model-a"] and one.steps == one.steps_kept == 1
    assert [w.model for w in two.modellers] == ["model-b"] and two.steps == 2
    assert (one.version, two.version) == (1, 2) and one.submission == two.submission == 1
    assert AgentModel.load(out / AGENT_FOLDER) == two

    c = compare_runs(out, out, agent_versions=(1, 2))
    assert all(s.surfaces.identical for s in c.structures) and c.how_made.same_recipe
    assert (c.agents.a.version, c.agents.b.version) == (1, 2)
    assert c.agents.between and c.agents.a.modellers == one.modellers
    assert not c.agents.between["block"].identical
    text = as_table(c)
    assert "modeller: anthropic model-a; 1 steps, 1 kept" in text and "model-b" in text
    assert compare_runs(out, out).agents.a.version == 2  # the current one
    with pytest.raises(NotComparable, match=r"Run B has no agent's version 7. It has: 1, 2\."):
        compare_runs(out, out, agent_versions=(1, 7))
    assert cli.main(["compare", str(out), "--agent-versions", "1", "2"]) == 0
    assert "version 1, made by agent" in capsys.readouterr().out
    assert cli.main(["compare", str(out)]) == 3


def test_an_audit_changes_the_version_it_is_about(place):
    out = run_folder(place)
    modeller, auditor = caller(place, "m", "model-a"), caller(place, "a", "model-b")
    space = opened(modeller)
    apply(modeller, space, ["s1", "s2"], REBUILD)
    submit(modeller, space)
    first = AgentModel.load(out / AGENT_FOLDER)
    assert (first.auditors, first.audit_rounds, first.audit) == ([], 0, "not_audited")
    seen = look(auditor)
    ok(decide(auditor, seen, "s1", "reject", "no_benefit"))
    auditor.session.worker = worker("model-c")
    ok(decide(auditor, seen, "s2", "no_objection"))
    version = AgentModel.load(versions(out)[1])
    assert version == AgentModel.load(out / AGENT_FOLDER) and list(versions(out)) == [1]
    assert [w.model for w in version.auditors] == ["model-b", "model-c"]
    assert version.audit_rounds == 1 and version.counts["rejected"] == 1

    # s2 changes, so what model-c said about it lapses. The rejection by model-b stays.
    apply(modeller, space, ["s2"], [{"name": "fair"}])
    submit(modeller, space)
    second = AgentModel.load(versions(out)[2])
    assert [w.model for w in second.auditors] == ["model-b"] and second.submission == 2
    assert AgentModel.load(versions(out)[1]) == version


def test_what_an_audit_takes_away_is_kept_as_it_was_handed_in(place):
    out = run_folder(place)
    modeller, auditor = caller(place, "m", "model-a"), caller(place, "a", "model-b")
    space = opened(modeller)
    apply(modeller, space, ["s1", "s2"], REBUILD)
    submit(modeller, space)
    first = AgentModel.load(out / AGENT_FOLDER)
    assert not (versions(out)[1] / HANDED_IN).exists()  # nothing was replaced yet
    seen = look(auditor)
    ok(decide(auditor, seen, "s1", "reject", "no_benefit"))
    ok(decide(auditor, seen, "s2", "care", "close_to_limit"))
    assert AgentModel.load(versions(out)[1]).counts["rejected"] == 1
    # Not what the first decision left: what the agent gave. Loading checks the model's hash.
    assert AgentModel.load(versions(out)[1] / HANDED_IN) == first
    assert not list((out / VERSIONS_FOLDER).glob(".*"))


def test_a_version_that_was_written_and_not_kept_is_kept_before_the_next(place):
    """As a program that ended between the two leaves it."""
    out = run_folder(place)
    registry = caller(place, "m", "model-a")
    space = opened(registry)
    apply(registry, space, ["s1"], REBUILD)
    submit(registry, space)
    submit(registry, space)
    second = AgentModel.load(out / AGENT_FOLDER)
    shutil.rmtree(out / VERSIONS_FOLDER / "2")
    (out / VERSIONS_FOLDER / "2").mkdir()
    submit(registry, space)
    assert list(versions(out)) == [1, 2, 3] and AgentModel.load(versions(out)[2]) == second


def test_a_copy_that_was_cut_short_loses_no_version(tmp_path):
    (tmp_path / AGENT_FOLDER).mkdir()
    record = tmp_path / AGENT_FOLDER / AGENT_RECORD
    record.write_text('{"version": 1, "n": "first"}')
    assert reserve(tmp_path) == 2
    one = tmp_path / VERSIONS_FOLDER / "1"
    one.rename(one.with_name(".old-1"))  # the new copy never took its place
    record.write_text('{"version": 1, "n": "audited"}')
    keep(tmp_path, 1)
    assert "audited" in (one / AGENT_RECORD).read_text()
    assert "first" in (one / HANDED_IN / AGENT_RECORD).read_text()


def test_a_late_audit_does_not_bring_back_an_older_version(place):
    out = run_folder(place)
    one, two = caller(place, "one", "model-a"), caller(place, "two", "model-b")
    auditor = caller(place, "a")
    space = opened(one)
    apply(one, space, ["s1"], REBUILD)
    submit(one, space)
    seen = look(auditor)
    other = opened(two)
    apply(two, other, ["s2"], REBUILD)
    submit(two, other)
    late = decide(auditor, seen, "s1", "reject", "no_benefit")
    assert late["error"]["details"]["reason"]["code"] == "submission_changed"
    assert AgentModel.load(out / AGENT_FOLDER).modellers[0].model == "model-b"
    ok(decide(auditor, look(auditor), "s2", "no_objection"))


def test_two_models_in_one_workspace_are_both_named(place):
    registry = caller(place, "m", "model-a")
    space = opened(registry)
    apply(registry, space, ["s1"], REBUILD)
    registry.session.worker = worker("model-b")
    apply(registry, space, ["s2"], REBUILD)
    submit(registry, space)
    made = AgentModel.load(run_folder(place) / AGENT_FOLDER)
    assert [w.model for w in made.modellers] == ["model-a", "model-b"]


def test_without_a_known_model_nothing_is_claimed(place):
    registry = caller(place, "m")
    space = opened(registry)
    apply(registry, space, ["s1"], REBUILD)
    submit(registry, space)
    out = run_folder(place)
    assert AgentModel.load(out / AGENT_FOLDER).modellers == []
    assert "modeller: not recorded" in as_table(compare_runs(out, out))


def test_a_record_from_before_loads_and_its_version_is_kept(place):
    registry = caller(place, "m", "model-a")
    space = opened(registry)
    apply(registry, space, ["s1"], REBUILD)
    submit(registry, space)
    out = run_folder(place)
    path = out / AGENT_FOLDER / AGENT_RECORD
    old = json.loads(path.read_text())
    for name in ("version", "modellers", "auditors", "steps", "steps_kept", "submission", "audit_rounds"):
        del old[name]
    path.write_text(json.dumps(old | {"schema_version": "0.2"}))
    from trasluz.core.hashing import write_sidecar

    write_sidecar(path)
    shutil.rmtree(out / VERSIONS_FOLDER)
    before = AgentModel.load(out / AGENT_FOLDER)
    assert before.schema_version == "0.2" and before.modellers == [] and before.steps is None
    submit(registry, space)
    assert AgentModel.load(versions(out)[1]) == before
    assert AgentModel.load(versions(out)[2]).version == 2


def test_a_number_that_was_never_finished_is_no_version(tmp_path):
    assert versions(tmp_path) == {}
    assert (reserve(tmp_path), reserve(tmp_path)) == (1, 2) and versions(tmp_path) == {}
    (tmp_path / AGENT_FOLDER).mkdir()
    (tmp_path / AGENT_FOLDER / AGENT_RECORD).write_text("{}")
    keep(tmp_path, 2)
    assert list(versions(tmp_path)) == [2] and reserve(tmp_path) == 3


def test_the_loop_says_who_works(place):
    """From the chat to the file: the kind, the names, the skills. No address and no key."""

    class Named(Scripted):
        def send(self, body):
            return replace(super().send(body), model="big-model-2026-12")

    config = ProviderConfig(
        "openai_compatible", "big-model", api_key=KEY, base_url="https://models.example.org/v1"
    )
    registry = Registry(place, session=place.session("chat"), caller="chat")
    space = {}

    def open_it(body):
        return [("model_open", {"report_id": report(registry)})]

    def work(body):
        space["workspace_id"] = next(iter(registry.session.issued("mw")))
        return [
            ("model_apply", {**space, "structure_ids": ["s1"], "operations": REBUILD}),
            ("get_skills", {"modelling": "modeller"}),
        ]

    client = Named(open_it, work, lambda _: [("model_submit", space)], "Listo.", config=config)
    chat = ChatSession(registry, config, client=client)
    run(chat.send("hola"))
    path = run_folder(place) / AGENT_FOLDER / AGENT_RECORD
    (made,) = AgentModel.load(path.parent).modellers
    assert (made.provider, made.model) == ("openai_compatible", "big-model")
    assert made.reported_model == "big-model-2026-12" and made.program_version == __version__
    assert len(made.instructions_sha256) == 64
    # The last two come on demand, together.
    assert set(made.skills) == {CORE, "identify-study", "explain-patient", "blender-modeller", "model-eyes"}
    assert all(len(sha) == 64 for sha in made.skills.values())
    everything = "".join(
        p.read_text() for p in place.root.rglob("*.json") if p.stat().st_size < 5_000_000
    )
    assert KEY not in everything and "models.example.org" not in everything
