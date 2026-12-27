"""The whole chain on phantoms, with the phantom's own labels in place of a model."""

import json

import numpy as np
import pytest

from trasluz import phantoms
from trasluz.core.hashing import verify_sidecar
from trasluz.core.report import FidelityReport
from trasluz.core.structures import State, Tier
from trasluz.core.volume import load_nifti, save_nifti
from trasluz.export import read_glb
from trasluz.phantoms import mirror_without_affine
from trasluz.run import run_study


def _study(tmp_path, phantom):
    """A folder that holds only the image, and the labels next to it."""
    source = tmp_path / "study"
    source.mkdir()
    save_nifti(phantom.image, source / "image.nii.gz")
    save_nifti(phantom.labels, tmp_path / "labels.nii.gz")
    phantom.table.save(tmp_path / "structures.json")
    return source, tmp_path / "labels.nii.gz", tmp_path / "structures.json"


def _run(tmp_path, phantom):
    source, labels, table = _study(tmp_path, phantom)
    return run_study(source, tmp_path / "out", labels_path=labels, table_path=table)


def test_chiral_block_goes_from_study_to_glb_the_right_way_round(tmp_path):
    result = _run(tmp_path, phantoms.chiral_block(spacing=(1.0, 1.0, 1.0)))
    assert result.status == "complete", result.reason
    report = FidelityReport.load(result.report_path)
    assert {s.key for s in report.structures} == {
        "block",
        "marker_right",
        "marker_anterior",
        "marker_superior",
    }
    # A NIfTI file does not say how its slices were acquired, so it cannot be tier A.
    assert report.best_possible_tier is Tier.B
    states = {s.key: s.state for s in report.structures}
    # Nothing in this phantom can confirm left and right, so the one sided structure
    # asks for care; the others pass every check.
    assert states.pop("marker_right") is State.CARE
    assert all(state is State.CONSISTENT for state in states.values()), report.structures

    nodes, _ = read_glb(result.glb_path)
    centre = {name: node.points.mean(axis=0) for name, node in nodes.items()}
    block = centre["block"]
    # glTF: +X is the patient's left, +Y the head, +Z the front.
    assert centre["marker_right"][0] < block[0] - 0.02
    assert centre["marker_superior"][1] > block[1] + 0.02
    assert centre["marker_anterior"][2] > block[2] + 0.02


def test_thick_slices_cap_the_tier_at_b(tmp_path):
    result = _run(tmp_path, phantoms.chiral_block(spacing=(0.5, 0.5, 4.4)))
    assert result.status == "complete", result.reason
    report = FidelityReport.load(result.report_path)
    assert report.best_possible_tier is Tier.B
    assert all(s.tier is Tier.B for s in report.structures)
    assert "thick_slices" in report.acquisition.limits
    # Surfaces are made from a map filled in between the slices; everything else keeps the scan's
    # own grid, and a hard check proves the filled map equals the labels on every measured slice.
    filled = load_nifti(result.out_dir / "prepare" / "labels.nii.gz")
    kept = load_nifti(result.out_dir / "segment" / "labels.nii.gz")
    assert max(filled.spacing) <= 1.0 < max(kept.spacing)
    assert kept.shape == tuple(report.acquisition.shape)
    checks = {g.check: g.outcome.value for g in report.study_gates}
    assert checks["measured_slices_unchanged"] == "pass"


def test_thin_slices_are_not_filled_in(tmp_path):
    result = _run(tmp_path, phantoms.sphere(spacing=(1.0, 1.0, 1.0)))
    assert not (result.out_dir / "prepare").exists()


def test_volumes_in_the_report_match_the_phantom(tmp_path):
    phantom = phantoms.sphere(spacing=(1.0, 1.0, 1.0))
    result = _run(tmp_path, phantom)
    report = FidelityReport.load(result.report_path)
    for s in report.structures:
        voxels = np.count_nonzero(phantom.labels.data == s.label)
        assert s.volume_mm3 == pytest.approx(voxels * phantom.labels.voxel_volume_mm3)
        assert s.mesh is not None and s.mesh.watertight


def test_a_mirror_that_cannot_be_detected_is_never_called_consistent(tmp_path):
    """Flipping the label array without its affine moves marker_right to the left.

    This phantom has no organ or left/right pair to compare, so gate 2 has no
    evidence and cannot catch it. The sided structure must then carry a warning:
    a check that did not run is not a pass.
    """
    phantom = phantoms.chiral_block(spacing=(1.0, 1.0, 1.0))
    source, labels, table = _study(tmp_path, phantom)
    lateral = int(np.argmax(np.abs(phantom.labels.affine[0, :3])))
    save_nifti(mirror_without_affine(phantom.labels, lateral), labels)
    result = run_study(source, tmp_path / "out", labels_path=labels, table_path=table)
    report = FidelityReport.load(result.report_path)
    assert "sides_unconfirmed" in report.acquisition.limits
    marker = report.structure("marker_right")
    assert marker.state is State.CARE
    assert any(g.check == "laterality_unverified" for g in marker.gates)


def test_explanations_are_written_without_a_model(tmp_path):
    result = _run(tmp_path, phantoms.sphere(spacing=(1.0, 1.0, 1.0)))
    for audience in ("patient", "clinician"):
        assert (result.out_dir / f"explanation-{audience}.json").exists()


def test_the_run_folder_says_how_the_run_ended_and_keeps_the_labels(tmp_path):
    result = _run(tmp_path, phantoms.sphere(spacing=(1.0, 1.0, 1.0)))
    record = json.loads((result.out_dir / "run.json").read_text())
    assert record["status"] == "complete" and record["stack_id"] == result.stack_id
    assert record["report"] == "fidelity-report.json" and record["model"] == "model.glb"
    verify_sidecar(result.out_dir / "run.json")
    for name in ("labels.nii.gz", "structures.json"):
        verify_sidecar(result.out_dir / "segment" / name)


def test_a_refused_run_leaves_its_reason_in_the_folder(tmp_path):
    source = tmp_path / "empty"
    source.mkdir()
    result = run_study(source, tmp_path / "out")
    assert result.status == "refused"
    record = json.loads((tmp_path / "out" / "run.json").read_text())
    assert record["status"] == "refused" and record["reason"] == result.reason
    assert record["report"] is None and record["model"] is None


def test_a_run_that_stops_does_not_keep_an_earlier_model(tmp_path):
    first = _run(tmp_path, phantoms.sphere(spacing=(1.0, 1.0, 1.0)))
    assert first.glb_path.exists()
    empty = tmp_path / "empty"
    empty.mkdir()
    second = run_study(empty, tmp_path / "out")
    assert second.status == "refused"
    assert not (tmp_path / "out" / "model.glb").exists()
    assert not (tmp_path / "out" / "fidelity-report.json").exists()


def test_a_crash_is_recorded_and_not_called_complete(tmp_path, monkeypatch):
    _run(tmp_path, phantoms.sphere(spacing=(1.0, 1.0, 1.0)))

    def broken(*args, **kwargs):
        raise RuntimeError("a path or a header value that must not be recorded")

    monkeypatch.setattr("trasluz.run.build_meshes", broken)
    source, labels, table = tmp_path / "study", tmp_path / "labels.nii.gz", tmp_path / "structures.json"
    with pytest.raises(RuntimeError):
        run_study(source, tmp_path / "out", labels_path=labels, table_path=table)
    record = json.loads((tmp_path / "out" / "run.json").read_text())
    assert record["status"] == "error" and record["reason"] == "RuntimeError"
    assert not (tmp_path / "out" / "model.glb").exists()


def test_two_runs_cannot_write_to_one_folder(tmp_path):
    from trasluz.run import RunFolderBusy, _only_run_in

    out = tmp_path / "out"
    out.mkdir()
    with _only_run_in(out), pytest.raises(RunFolderBusy), _only_run_in(out):
        pass


def test_the_limits_of_the_study_travel_with_the_model_files(tmp_path):
    result = _run(tmp_path, phantoms.chiral_block(spacing=(0.5, 0.5, 4.4)))
    report = FidelityReport.load(result.report_path)
    assert "thick_slices" in report.acquisition.limits
    for path in (result.glb_path, *sorted((result.out_dir / "levels").glob("*.glb"))):
        _, extras = read_glb(path)
        assert extras["limits"] == report.acquisition.limits, path.name
        assert extras["best_possible_tier"] == "B"


def test_a_coarse_level_that_fails_gate_5_keeps_the_finer_triangles(tmp_path, monkeypatch):
    """The run must finish, and the coarse level must not show what failed the check."""
    import trasluz.run as run_module

    real, calls = run_module.check_roundtrips, []

    class Failed:
        """The same measurement, reported as outside the limits."""

        passed = False

        def __init__(self, result):
            self.deviation, self.facts, self.gates = result.deviation, result.facts, result.gates

    def check(meshes, labels, **kwargs):
        results = real(meshes, labels, **kwargs)
        calls.append(len(calls))
        if len(calls) == 3:  # the full meshes (also lod0), lod1, then lod2
            results = {**results, "block": Failed(results["block"])}
        return results

    monkeypatch.setattr(run_module, "check_roundtrips", check)
    result = _run(tmp_path, phantoms.chiral_block(spacing=(1.0, 1.0, 1.0)))
    assert result.status == "complete", result.reason
    index = json.loads((result.out_dir / "levels" / "levels.json").read_text())
    by_name = {level["name"]: level["structures"] for level in index["levels"]}
    assert by_name["lod2"]["block"]["n_triangles"] == by_name["lod1"]["block"]["n_triangles"]
    assert by_name["lod2"]["block"]["error"] == by_name["lod1"]["block"]["error"]
    assert (
        by_name["lod2"]["marker_right"]["n_triangles"]
        <= by_name["lod1"]["marker_right"]["n_triangles"]
    )
    assert len(calls) == 3


class _Failed:
    """A measurement of gate 5, reported as outside the limits."""

    passed = False

    def __init__(self, result):
        self.deviation, self.facts, self.gates = result.deviation, result.facts, result.gates


def test_a_longer_fill_between_slices_that_fails_gate_5_gives_way_to_the_usual_one(
    tmp_path, monkeypatch
):
    """The study's own slices may choose a longer fill, but gate 5 has the last word."""
    import trasluz.run as run_module
    from trasluz.phantoms import Cylinder, make_grid
    from trasluz.phantoms.generate import Item, render
    from trasluz.prepare.records import InterpolationRecord

    a = np.radians(55)
    rod = Cylinder((0.3, -0.2, 0.4), (np.sin(a), 0, np.cos(a)), radius=11, length=36)
    shape = (120, 120, 13)
    grid = make_grid(shape, (0.5, 0.5, 4.4), centre=(0, 0, 0))
    phantom = render("rod", [Item("rod", rod, 100.0)], shape, grid, subsamples=1)

    real, calls, records = run_module.check_roundtrips, [], []

    def check(meshes, labels, **kwargs):
        results = real(meshes, labels, **kwargs)
        calls.append(len(calls))
        records.append(InterpolationRecord.load(tmp_path / "out" / "prepare" / "interpolation.json"))
        if len(calls) == 1:  # the surface made with the longer fill
            results = {**results, "rod": _Failed(results["rod"])}
        return results

    monkeypatch.setattr(run_module, "check_roundtrips", check)
    result = _run(tmp_path, phantom)
    assert result.status == "complete", result.reason
    first, last = records[0].structures[0], records[-1].structures[0]
    assert first.hold_out.result == "other_reach_predicts_better" and first.reach_intervals > 0.5
    assert last.hold_out.result == "other_reach_not_accepted" and last.reach_intervals == 0.5
    report = FidelityReport.load(result.report_path)
    assert report.structure("rod").state is not State.NOT_RELIABLE
    assert (result.out_dir / "model.glb").exists()
