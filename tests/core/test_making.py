"""The record of how a run was made: what its hash covers, and what it may say about the machine."""

import getpass
import platform
import subprocess
from pathlib import Path

import pytest

from trasluz.core import origin
from trasluz.core.making import GateMade, Images, Machine, Making, Program, StageMade


def making(**more):
    given = {
        "program": Program(version="1", source_sha256="s", libraries={"vtk": "9"}),
        "images": Images(modality="CT", series_sha256="i", shape=(3, 4, 5)),
        "stages": [
            StageMade(
                name="mesh",
                settings={"iterations": 150, "bound_mm": 0.5, "limit": None},
                structures={"rod": {"reach_intervals": 0.75}},
                seconds=1.5,
            )
        ],
        "gates": [GateMade(gate=5, name="x", ran=True, limits={"p95": 1.0})],
    }
    return Making(**(given | more)).sealed()


def test_the_same_recipe_whenever_and_wherever_it_was_followed():
    a = making()
    stage = a.stages[0].model_copy(update={"seconds": 99.0})
    b = making(stages=[stage], machine=Machine(cpu="another", gpu="one"))
    assert a.run_id != b.run_id and a.recipe_sha256 == b.recipe_sha256


@pytest.mark.parametrize(
    "more",
    [
        {"program": Program(version="1", source_sha256="t", libraries={"vtk": "9"})},
        {"program": Program(version="1", source_sha256="s", libraries={"vtk": "9.1"})},
        {"images": Images(modality="CT", series_sha256="j", shape=(3, 4, 5))},
        {"images": None},
        {"stages": []},
        {"stages": [StageMade(name="mesh", structures={"rod": {"reach_intervals": 0.5}})]},
        {"gates": [GateMade(gate=5, name="x", ran=True, limits={"p95": 1.1})]},
    ],
)
def test_the_recipe_changes_with_whatever_shapes_the_result(more):
    assert making(**more).recipe_sha256 != making().recipe_sha256


def test_a_commit_that_changes_no_source_file_leaves_the_recipe():
    program = making().program.model_copy(update={"revision": "f" * 40, "uncommitted_changes": True})
    assert making(program=program).recipe_sha256 == making().recipe_sha256


def test_the_record_survives_its_file():
    a = making()
    b = Making.model_validate_json(a.model_dump_json())
    assert b == a and b.recipe() == a.recipe_sha256


# -- the program --------------------------------------------------------------------


def test_the_source_hash_sees_code_and_tables_and_no_caches(tmp_path):
    for name in origin.SHAPES_A_RESULT:
        at = tmp_path / name
        if at.suffix:
            at.write_text("x")
        else:
            (at / "resources").mkdir(parents=True)
            (at / "resources/table.json").write_text("{}")
    before = origin._source_hash(tmp_path)
    (tmp_path / "mesh/__pycache__").mkdir()
    (tmp_path / "mesh/__pycache__/a.pyc").write_text("x")
    (tmp_path / "app").mkdir()
    (tmp_path / "app/server.py").write_text("x")
    assert origin._source_hash(tmp_path) == before
    (tmp_path / "verify/resources/table.json").write_text("[]")
    assert origin._source_hash(tmp_path) != before


def _git(root, *words):
    subprocess.run(
        ["git", "-C", root, "-c", "user.name=t", "-c", "user.email=t@example.org", *words],
        check=True, capture_output=True,
    )  # fmt: skip


@pytest.fixture
def checkout(tmp_path):
    package = tmp_path / "root/src/trasluz"
    package.mkdir(parents=True)
    (package / "a.py").write_text("1")
    root = package.parents[1]
    _git(root, "init", "-q")
    _git(root, "add", ".")
    _git(root, "commit", "-q", "-m", "x")
    return root


def _head(root):
    command = ["git", "-C", root, "rev-parse", "HEAD"]
    done = subprocess.run(command, capture_output=True, text=True, check=True)
    return done.stdout.strip()


def test_the_commit_is_read_without_git_from_every_form_of_checkout(checkout, tmp_path):
    assert origin._checkout(checkout / "src/trasluz") == checkout
    assert origin._revision(checkout) == _head(checkout)
    _git(checkout, "worktree", "add", "-q", tmp_path / "linked")
    assert origin._revision(tmp_path / "linked") == _head(checkout)
    _git(checkout, "pack-refs", "--all")
    assert origin._revision(checkout) == _head(checkout)
    assert origin._revision(tmp_path / "linked") == _head(checkout)
    _git(checkout, "checkout", "-q", "--detach")
    assert origin._revision(checkout) == _head(checkout)


def test_uncommitted_changes_are_those_of_the_source(checkout):
    assert origin._uncommitted(checkout) is False
    (checkout / "notes.md").write_text("x")
    assert origin._uncommitted(checkout) is False
    (checkout / "src/trasluz/a.py").write_text("2")
    assert origin._uncommitted(checkout) is True


def test_without_git_and_without_a_checkout_it_says_that_it_does_not_know(
    checkout, tmp_path, monkeypatch
):
    monkeypatch.setenv("PATH", str(tmp_path))
    assert origin._uncommitted(checkout) is None
    assert origin._revision(checkout) is not None
    (checkout / ".git/HEAD").write_text("ref: refs/heads/none")
    assert origin._revision(checkout) is None
    assert origin._checkout(tmp_path / "site-packages/trasluz") is None


# -- the machine ----------------------------------------------------------------------


def test_the_machine_is_a_class_and_not_a_name():
    m = origin.machine(threads=4, gpu={"name": "A card", "driver": "1.2", "total_mb": 8192})
    assert (m.gpu, m.gpu_memory_mb, m.threads) == ("A card", 8192, 4)
    assert m.cores >= 1 and m.memory_gb > 0 and m.cpu
    text = m.model_dump_json()
    for name in (platform.node(), getpass.getuser(), str(Path.home())):
        assert len(name) < 3 or name not in text


def test_a_container_states_the_memory_it_may_use(tmp_path):
    limit = tmp_path / "memory.max"
    limit.write_text("1073741824\n")
    assert origin._memory_gb(limit) == 1.0
    limit.write_text("max\n")
    assert origin._memory_gb(limit) == origin._memory_gb(tmp_path / "none")
