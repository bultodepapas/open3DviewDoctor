"""A run folder says how the run was made, however the run ended."""

import json
import subprocess
import sys

import numpy as np
import pytest

from trasluz import phantoms
from trasluz.core import origin
from trasluz.core.making import Making
from trasluz.core.report import ToolRecord
from trasluz.core.volume import save_nifti
from trasluz.phantoms import Cylinder, make_grid
from trasluz.phantoms.generate import Item, render
from trasluz.run import run_study
from trasluz.segment import SegmentationResult


def _run(tmp_path, phantom, out="out", **more):
    folder = tmp_path / "phantom"
    phantom.save(folder)
    given = {
        "labels_path": folder / "labels.nii.gz", "table_path": folder / "structures.json"
    }  # fmt: skip
    return run_study(folder / "image.nii.gz", tmp_path / out, **(given | more))


def _stages(making):
    return {s.name: s for s in making.stages}


@pytest.fixture(scope="module")
def slanted():
    """A slanted rod in slices 4.4 mm apart: its own slices choose a longer fill between them."""
    a = np.radians(55)
    rod = Cylinder((0.3, -0.2, 0.4), (np.sin(a), 0, np.cos(a)), radius=11, length=36)
    shape = (120, 120, 13)
    grid = make_grid(shape, (0.5, 0.5, 4.4), centre=(0, 0, 0))
    return render("rod", [Item("rod", rod, 100.0)], shape, grid, subsamples=1)


def test_the_record_names_every_stage_its_settings_and_its_time(tmp_path, slanted):
    result = _run(tmp_path, slanted)
    made = Making.of_run(result.out_dir)
    assert made == result.making and made.recipe() == made.recipe_sha256
    stages = _stages(made)
    assert list(stages) == [
        "ingest", "triage", "segment", "gates_2_3", "prepare", "mesh", "gate_5", "levels",
        "export", "explain",
    ]  # fmt: skip
    timed = {name: s.seconds for name, s in stages.items() if s.seconds is not None}
    assert timed == result.seconds
    assert stages["triage"].settings["stack"] == result.stack_id
    assert stages["triage"].settings["chosen_by"] == "rules" and stages["triage"].settings["reason"]
    assert stages["segment"].settings["labels_from"].startswith("a label map supplied")
    assert stages["prepare"].settings["filled"] is True
    assert stages["prepare"].structures["rod"]["test"] == "other_reach_chosen"
    assert stages["prepare"].structures["rod"]["reach_intervals"] > 0.5
    assert stages["mesh"].settings["iterations"] == 150
    assert stages["levels"].settings["names"] == ["lod0", "lod1", "lod2"]
    assert made.images.shape == slanted.image.shape
    gates = {g.gate: g for g in made.gates}
    assert {n for n, g in gates.items() if g.ran} == {1, 3, 5}  # nothing here has a side
    assert gates[5].limits["deviation_p95_voxels"] == 1.0 and gates[3].limits["min_voxels"] == 10
    assert "mesh_self_intersection" in gates[5].checks_not_run and gates[4].limits == {}


def test_two_runs_made_alike_have_one_recipe_and_two_ids(tmp_path):
    a, b = (_run(tmp_path, phantoms.sphere(), out).making for out in ("a", "b"))
    assert a.recipe_sha256 == b.recipe_sha256 and a.run_id != b.run_id
    c = _run(tmp_path, phantoms.sphere(), "c", second_reader=False).making
    assert c.recipe_sha256 != a.recipe_sha256


def test_a_fill_that_gate_5_took_back_is_named(tmp_path, slanted, monkeypatch):
    import trasluz.run as run_module

    real, calls = run_module.check_roundtrips, []

    class Failed:
        passed = False

        def __init__(self, r):
            self.deviation, self.facts, self.gates = r.deviation, r.facts, r.gates

    def check(meshes, labels, **kwargs):
        found = real(meshes, labels, **kwargs)
        calls.append(1)
        return {k: Failed(r) for k, r in found.items()} if len(calls) == 1 else found

    monkeypatch.setattr(run_module, "check_roundtrips", check)
    rod = _stages(_run(tmp_path, slanted).making)["prepare"].structures["rod"]
    assert rod == {
        "reach_intervals": 0.5,
        "test": "other_reach_taken_back_by_gate_5",
        "shape_between": "the slices alone",
    }


@pytest.mark.parametrize("device", ["gpu", "cpu"])
def test_a_models_settings_and_the_card_it_used(tmp_path, monkeypatch, device):
    phantom = phantoms.sphere()

    def fake(volume_path, out_dir, task, *, allow_preview):
        out_dir.mkdir()
        save_nifti(phantom.labels, out_dir / "labels.nii.gz")
        phantom.table.save(out_dir / "structures.json")
        return SegmentationResult(
            label_map=phantom.labels,
            table=phantom.table,
            tool=ToolRecord(
                name="Model", version="2", role="segmentation", checksum="abc",
                parameters={"task": task, "step": "split", "model_resolution_mm": 1.5},
            ),
            provenance={
                "model_resolution_mm": 1.5,
                "device": device,
                "gpu": {"name": "A card", "driver": "1", "total_mb": 8192},
                "attempts": [{"step": "default"}, {"step": "split"}],
            },
            label_map_path=out_dir / "labels.nii.gz",
            table_path=out_dir / "structures.json",
            provenance_path=out_dir / "provenance.json",
            preview=False,
        )  # fmt: skip

    monkeypatch.setattr("trasluz.segment.segment", fake)
    made = _run(tmp_path, phantom, labels_path=None, table_path=None, task="total").making
    said = _stages(made)["segment"].settings
    assert (said["model"], said["version"], said["weights_sha256"]) == ("Model", "2", "abc")
    assert said["task"] == "total" and said["steps_tried"] == ["default", "split"]
    assert said["step"] == "split" and said["device"] == device
    assert made.machine.gpu == ("A card" if device == "gpu" else None)


def test_a_refused_run_says_how_far_it_came(tmp_path):
    (tmp_path / "empty").mkdir()
    result = run_study(tmp_path / "empty", tmp_path / "out")
    made = Making.of_run(tmp_path / "out")
    assert result.status == "refused" and list(_stages(made)) == ["ingest"]
    assert made.images is None and not any(g.ran for g in made.gates)


def test_a_crash_leaves_the_record_without_the_errors_text(tmp_path, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("CANARY")

    monkeypatch.setattr("trasluz.run.build_meshes", broken)
    with pytest.raises(RuntimeError):
        _run(tmp_path, phantoms.sphere())
    assert list(_stages(Making.of_run(tmp_path / "out")))[-1] == "prepare"
    assert "CANARY" not in (tmp_path / "out/run.json").read_text()


def test_the_record_holds_no_path(tmp_path):
    result = _run(tmp_path, phantoms.sphere())
    assert str(tmp_path) not in (result.out_dir / "run.json").read_text()


def test_a_run_from_before_the_record_is_no_error(tmp_path):
    (tmp_path / "run.json").write_text(json.dumps({"status": "complete", "seconds": {}}))
    assert Making.of_run(tmp_path) is None


def test_the_source_hash_covers_every_module_a_run_loads():
    """A stage in a new folder must be added to ``SHAPES_A_RESULT``."""
    code = "import sys, trasluz.run, trasluz.segment; print(*(m for m in sys.modules))"
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    loaded = {m.split(".")[1] for m in done.stdout.split() if m.startswith("trasluz.")}
    assert loaded and loaded <= {name.removesuffix(".py") for name in origin.SHAPES_A_RESULT}
