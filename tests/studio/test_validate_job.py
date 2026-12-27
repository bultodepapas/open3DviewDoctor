import ast
import json
import subprocess
import sys
from pathlib import Path

import pytest
import validate_job as v

STUDIO = Path(v.__file__).parent
SHA = "0" * 64


def job(template="turntable", **changes):
    base = {
        "template": template,
        "version": 2,
        "model": "/data/model.glb",
        "model_sha256": SHA,
        "out_dir": "/data/renders",
    }
    if template == "context":
        base["focus"] = ["kidney_left"]
    return {k: x for k, x in (base | changes).items() if x is not ...}


def problems(value):
    with pytest.raises(v.JobError) as caught:
        v.check(value)
    return caught.value.problems


def test_defaults_are_filled_in_and_the_job_is_not_changed():
    given = job()
    full = v.check(given)
    assert (full["frames"], full["fps"], full["seed"], full["hide"]) == (72, None, 0, [])
    assert given == job()
    assert v.check(full | {"fps": 24, "labels": "/data/labels.nii.gz"})["fps"] == 24


def test_default_lists_are_not_shared():
    v.check(job())["hide"].append("x")
    assert v.check(job())["hide"] == []


@pytest.mark.parametrize(
    "changes",
    [
        {"model": "model.glb"},
        {"model": "/data/model.blend"},
        {"model": "/data/../etc/model.glb"},
        {"model": "/data/a\nb.glb"},
        {"model": ["/data/model.glb"]},
        {"model": ...},
        {"model_sha256": "ABC"},
        {"model_sha256": SHA + "\n"},
        {"model_sha256": ...},
        {"labels": "/data/labels.json"},
        {"out_dir": "renders"},
        {"frames": 3},
        {"frames": 361},
        {"frames": 72.0},
        {"frames": True},
        {"frames": "72"},
        {"fps": 0},
        {"width": 1201},
        {"width": 4096},
        {"samples": 0},
        {"seed": -1},
        {"start": "superior"},
        {"language": "fr"},
        {"language": None},
        {"theme": ["light"]},
        {"hide": "liver"},
        {"hide": ["liver", "liver"]},
        {"hide": [{}]},
        {"hide": ["a; import os"]},
    ],
)
def test_a_wrong_value_is_refused_and_named(changes):
    (problem,) = problems(job(**changes))
    assert problem.startswith(next(iter(changes)) + ":")


@pytest.mark.parametrize(
    "field",
    ["script", "python", "colour", "text", "caption", "blend", "expression", "scale_mm", "views"],
)
def test_a_job_cannot_carry_code_text_colours_or_measurements(field):
    assert problems(job(**{field: "x"})) == [f"unknown field: {field!r}"]


def test_every_problem_is_reported_at_once():
    assert len(problems(job(frames=1, width=1, extra=1))) == 3


@pytest.mark.parametrize(
    "changes", [{"focus": []}, {"focus": ...}, {"views": ["front"]}, {"views": []}, {"frames": 8}]
)
def test_context_fields(changes):
    assert problems(job("context", **changes))


def test_a_structure_cannot_be_shown_and_hidden():
    assert "kidney_left" in problems(job("context", hide=["kidney_left"]))[0]


@pytest.mark.parametrize(
    "value",
    [
        None,
        [],
        "x",
        {},
        {"template": "still"},
        job(version=1),
        job(version=True),
        job(template="run_python"),
        job(template=[]),
    ],
)
def test_unknown_templates_and_shapes(value):
    assert problems(value)


def test_a_file_with_a_repeated_field_nan_or_too_much_is_refused(tmp_path):
    path = tmp_path / "job.json"
    for text in ('{"template": "a", "template": "b"}', '{"seed": NaN}', "{", "[" * 100_000, "\xff"):
        path.write_text(text, encoding="latin-1")
        with pytest.raises(v.JobError):
            v.load(path)
    with pytest.raises(v.JobError):
        v.load(tmp_path / "missing.json")


def test_files_are_checked_against_the_job(tmp_path):
    model = tmp_path / "model.glb"
    model.write_bytes(b"model")
    good = v.check(
        job(model=str(model), model_sha256=v.sha256(model), out_dir=str(tmp_path / "out"))
    )
    v.check_files(good)
    (tmp_path / "out").mkdir()
    v.check_files(good)
    (tmp_path / "out" / "frame-0000.png").write_bytes(b"")
    model.write_bytes(b"another model")
    with pytest.raises(v.JobError) as caught:
        v.check_files(good | {"labels": str(tmp_path / "labels.nii.gz")})
    assert [p.split(":")[0] for p in caught.value.problems] == ["model", "labels", "out_dir"]


def test_command_line(tmp_path):
    path = tmp_path / "job.json"

    def run():
        command = [sys.executable, "-I", str(STUDIO / "validate_job.py"), str(path)]
        return subprocess.run(command, capture_output=True, text=True, check=False)

    path.write_text(json.dumps(job()))
    assert run().returncode == 0
    path.write_text(json.dumps(job(frames=0, script="x")))
    done = run()
    assert done.returncode == 1
    assert "frames" in done.stderr and "script" in done.stderr


def test_the_validator_needs_only_the_standard_library():
    tree = ast.parse((STUDIO / "validate_job.py").read_text(encoding="utf-8"))
    names = {
        a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names
    }
    names |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert names <= set(sys.stdlib_module_names)


# -- agreement with the rest of the project ---------------------------------------------------


def test_still_version_1_matches_the_template_and_the_tool():
    from trasluz.tools.schemas import StillJob

    tree = ast.parse((STUDIO / "templates" / "still.py").read_text(encoding="utf-8"))
    values = {
        n.targets[0].id: n.value
        for n in tree.body
        if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)
    }
    assert ast.literal_eval(values["ALLOWED"]) == {"template", "version", *v.SPECS["still", 1]}
    assert {k.value for k in values["VIEWS"].keys} == set(v.VIEWS)
    made = StillJob(model="/a/model.glb", out_dir="/a/out", views=["left"], hide=["liver"])
    assert v.check(made.model_dump())["samples"] == StillJob.model_fields["samples"].default


def test_every_script_carries_the_gpl_identifier():
    for path in STUDIO.rglob("*.py"):
        assert path.read_text(encoding="utf-8").startswith(
            "# SPDX-License-Identifier: GPL-3.0-or-later\n"
        )


def test_templates_run_no_text_as_code_and_use_no_geometry_operators():
    """Rule 5 and the geometry lock, checked on the source: what may never appear in a template."""
    code = {"exec", "eval", "compile", "__import__"}
    shaping = {
        "modifiers",
        "modifier_add",
        "shape_key_add",
        "remesh",
        "subdivide",
        "displacement_method",
    }
    for path in [*(STUDIO / "templates").glob("*.py"), *(STUDIO / "kit").glob("*.py")]:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                assert node.func.id not in code, path.name
            if isinstance(node, ast.Attribute):
                assert node.attr not in shaping, path.name
