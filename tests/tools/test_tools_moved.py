"""A workspace keeps its reports when its folder is moved, and one made before that still works."""

import hashlib
import json
import shutil

import pytest
from tools_helpers import build, make_workspace, ok

from trasluz.phantoms import chiral_block
from trasluz.tools import Registry, StudyEntry, TextApprovals, Workspace
from trasluz.tools.admin import add_phantom, main, swapped_trunk
from trasluz.tools.workspace import PATHS


def as_before(workspace, entry):
    """Key and fingerprint as they were made while no table of paths existed: from full paths."""
    source = workspace.path(entry.source)
    digest = hashlib.sha256()
    for item in (entry.source, entry.labels, entry.table):
        top = workspace.path(item)
        for f in [top] if top.is_file() else sorted(p for p in top.rglob("*") if p.is_file()):
            stat = f.stat()
            digest.update(f"{f}|{stat.st_size}|{stat.st_mtime_ns}\n".encode())
    return hashlib.sha256(str(source).encode()).hexdigest()[:16], digest.hexdigest()


def refuse(_):
    raise AssertionError("nothing may run again")


@pytest.fixture
def moved(tmp_path):
    """A workspace with one finished study and a picture order, before and after a move."""
    old, new = tmp_path / "old", tmp_path / "elsewhere" / "new"
    workspace = make_workspace(old, [add_phantom(old, "a", chiral_block())])
    registry = Registry(workspace, session=workspace.session("one"))
    done = build(registry)
    order = {"report_id": done["report_id"], "views": ["left"]}
    job = ok(registry.call("render_view", order))["job_id"]
    new.parent.mkdir()
    shutil.move(old, new)
    return new, done, job


def test_a_moved_workspace_finds_its_reports_and_orders(moved):
    root, done, job = moved
    workspace = Workspace(root)
    registry = Registry(workspace, session=workspace.session("one"), runner=refuse)
    (study,) = ok(registry.call("list_studies"))["studies"]
    assert (study["latest"]["status"], study["latest"]["report_id"]) == (
        "complete",
        done["report_id"],
    )
    again = ok(registry.call("build_model", {"study_id": study["study_id"]}))
    assert again["report_id"] == done["report_id"]
    said = {"report_id": done["report_id"], "language": "es", "audience": "patient"}
    assert ok(registry.call("get_report_text", said))["text"]["structures"]
    assert ok(registry.call("render_status", {"job_id": job}))["status"] == "queued"
    ok(registry.call("render_view", {"report_id": done["report_id"], "views": ["right"]}))
    assert not TextApprovals(workspace).records()


def test_a_file_that_changed_still_makes_a_new_input(moved):
    root, _, _ = moved
    (root / "studies" / "a" / "image.nii.gz").touch()
    (study,) = ok(Registry(Workspace(root)).call("list_studies"))["studies"]
    assert study["latest"]["status"] == "never_run"


def test_keys_are_those_of_workspaces_without_the_table(tmp_path):
    old, new = tmp_path / "old", tmp_path / "new"
    entry = add_phantom(old, "a", chiral_block())
    workspace = make_workspace(old, [entry])
    build(Registry(workspace))
    (key,) = workspace.studies()
    assert (key, workspace.fingerprint(key)) == as_before(workspace, entry)
    # So a workspace of an earlier version keeps its runs. From then on it can be moved.
    (workspace.private / PATHS).unlink()
    (study,) = ok(Registry(Workspace(old)).call("list_studies"))["studies"]
    assert study["latest"]["status"] == "complete"
    shutil.move(old, new)
    (study,) = ok(Registry(Workspace(new)).call("list_studies"))["studies"]
    assert study["latest"]["status"] == "complete"


def test_another_study_in_the_old_place_is_another_study(moved, tmp_path):
    root, _, _ = moved
    add_phantom(tmp_path / "old", "a", swapped_trunk())  # where the first one lay before
    config = json.loads((root / "workspace.json").read_text())
    place = str(tmp_path / "old" / "studies" / "a")
    config["studies"].append(StudyEntry(source=place, data_class="synthetic").model_dump())
    (root / "workspace.json").write_text(json.dumps(config))
    workspace = Workspace(root)
    assert len(workspace.studies()) == 2
    found = ok(Registry(workspace).call("list_studies"))["studies"]
    assert [s["latest"]["status"] for s in found] == ["complete", "never_run"]


def test_a_study_inside_the_workspace_is_written_relative_to_it(tmp_path, capsys):
    root, outside = tmp_path / "ws", tmp_path / "outside"
    assert main(["init", str(root)]) == 0
    for folder in (root / "studies" / "a", outside):
        folder.mkdir(parents=True)
        assert main(["add", str(root), str(folder)]) == 0
    sources = [e.source for e in Workspace(root).config.studies]
    assert sources == ["studies/a", str(outside.resolve())]
