"""Outlines at the image's resolution and other series of the study, wired into a run.

One solid, seen by three series of one study: sagittal T2, sagittal T1 and axial T2. The model is
replaced by the solid's own formula on a grid of 1.5 mm.
"""

import sys
from pathlib import Path

import numpy as np
import pytest
import synthetic_dicom as sd
from pydicom.uid import generate_uid

sys.path.insert(0, str(Path(__file__).parents[1] / "fuse"))

from series_phantom import coarse, image, inside, labels

from trasluz.core.gates import Outcome
from trasluz.core.recipe import STANDARD, Reconstruction
from trasluz.core.report import FidelityReport, ToolRecord
from trasluz.core.structures import Structure, StructureTable
from trasluz.core.volume import load_nifti, save_nifti
from trasluz.fuse.companions import FuseRecord
from trasluz.mesh.store import read_vtp
from trasluz.run import run_study
from trasluz.segment import SegmentationResult

MODEL = 1.5
NAMES = {"clinical_name": "Solid", "name_en": "solid", "name_es": "sólido", "model": "x"}
TABLE = StructureTable(structures=[Structure(label=1, key="solid", **NAMES)])


def write(folder, plane, number, study, frame, seed, sign=1, times=(100, 4000)):
    volume = image(plane, noise=3, seed=seed)
    values = np.rint(500 + sign * volume.data).astype(np.int16)
    n = volume.shape[2]
    slices = sd.Slices(
        values.transpose(2, 1, 0),
        [volume.index_to_patient([0, 0, k]) for k in range(n)],
        tuple(tuple(float(x) for x in volume.direction[:, a]) for a in (0, 1)),
        spacing=(volume.spacing[1], volume.spacing[0]),
        thickness=4.0,
    )
    tags = sd.Tags(
        study_uid=study,
        frame_of_reference=frame,
        series_number=number,
        extra={"EchoTime": times[0], "RepetitionTime": times[1], "ScanningSequence": "SE"},
    )
    sd.write_classic(slices, folder, tags, prefix=f"s{number}")


@pytest.fixture(scope="module")
def result(tmp_path_factory):
    return run_scene(tmp_path_factory.mktemp("resolution"), STANDARD)


def run_scene(tmp, reconstruction):
    study, frame = generate_uid(), generate_uid()
    write(tmp / "study", "sag", 1, study, frame, 1)
    write(tmp / "study", "sag", 2, study, frame, 2, sign=-1, times=(10, 500))
    write(tmp / "study", "ax", 3, study, frame, 3)
    asked = []

    def fake(volume_path, out_dir, task, *, allow_preview):
        asked.append(Path(out_dir).name)
        volume = load_nifti(volume_path)
        ijk = np.stack(np.meshgrid(*map(np.arange, volume.shape), indexing="ij"), -1)
        truth = inside(volume.index_to_patient(ijk.reshape(-1, 3))).reshape(volume.shape)
        found = coarse(volume.with_data(truth.astype(np.uint8)), MODEL)
        out_dir.mkdir(parents=True)
        save_nifti(found, out_dir / "labels.nii.gz")
        TABLE.save(out_dir / "structures.json")
        return SegmentationResult(
            label_map=found,
            table=TABLE,
            tool=ToolRecord(name="fake", version="0", role="segmentation"),
            provenance={"model_resolution_mm": MODEL},
            label_map_path=out_dir / "labels.nii.gz",
            table_path=out_dir / "structures.json",
            provenance_path=out_dir / "provenance.json",
            preview=False,
        )

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("trasluz.segment.segment", fake)
        done = run_study(
            tmp / "study", tmp / "out", task="total_mr", reconstruction=reconstruction
        )
    return done, asked


def gate(result, check):
    (found,) = [
        g
        for g in FidelityReport.load(result.report_path).structure("solid").gates
        if g.check == check
    ]
    return found


def test_the_labels_everyone_sees_are_the_refined_ones_and_the_models_are_kept(result):
    done, _ = result
    seen = load_nifti(done.out_dir / "segment/labels.nii.gz")
    model = load_nifti(done.out_dir / "segment/labels-model.nii.gz")
    truth = labels("sag")
    wrong = [np.count_nonzero(v.data != 0) for v in (seen, model)]
    assert wrong[0] != wrong[1]
    ijk = np.stack(np.meshgrid(*map(np.arange, seen.shape), indexing="ij"), -1).reshape(-1, 3)
    real = inside(seen.index_to_patient(ijk)).reshape(seen.shape)
    assert np.count_nonzero(real != (seen.data > 0)) < 0.6 * np.count_nonzero(
        real != (model.data > 0)
    )
    assert real.sum() == truth.data.sum()


def test_the_surface_is_held_to_the_scan_and_passes(result):
    done, _ = result
    assert done.status == "complete"
    made = {s.name: s for s in done.making.stages}
    assert made["gate_5"].settings["model_resolution_mm"] is None
    assert made["refine"].settings["model_resolution_mm"] == MODEL
    assert made["refine"].settings["judged_by_second_series"] is True
    assert made["refine"].structures["solid"]["changed"] is True
    points = read_vtp(done.out_dir / "mesh/display/solid.vtp").points
    assert inside(points).mean() == pytest.approx(0.5, abs=0.25)


def test_a_series_in_the_same_plane_judges_the_outline(result):
    found = gate(result[0], "image_edges")
    assert found.outcome is Outcome.PASS
    v = found.values
    assert v["shown_outline_second_series_on_edge"] > v["model_outline_second_series_on_edge"]


def test_a_series_in_another_plane_is_segmented_registered_and_compared(result):
    done, asked = result
    assert len(asked) == 2  # the chosen one and the axial one, not the second sagittal one
    record = FuseRecord.model_validate_json((done.out_dir / "fuse/fuse.json").read_text())
    (series,), (structure,) = record.series, record.structures
    assert series.used and series.shift_mm < 1
    assert structure.offered
    assert gate(done, "second_series").outcome is Outcome.PASS


def test_the_modeller_can_ask_the_other_series_again(result):
    """An inferred part is compared with every series that this run registered (decision 34)."""
    from trasluz.modeler.inferred import other_series
    from trasluz.modeler.rundir import RunFolder

    run = RunFolder(result[0].out_dir)
    (other,) = other_series(run)
    assert other.image.same_grid(other.labels) and set(np.unique(other.labels.data)) == {0, 1}
    assert np.abs(other.matrix[:3, 3]).max() < 1  # the two were drawn in one place
    points = run.measured("solid").points @ other.matrix[:3, :3].T + other.matrix[:3, 3]
    middle = other.labels.patient_to_index(points.mean(axis=0))
    assert other.labels.data[tuple(np.rint(middle).astype(int))] == 1


@pytest.mark.parametrize("passes", [("surface",), ("refine", "surface"), ("refine", "fusion", "surface")])
def test_selected_passes_use_only_the_requested_views(tmp_path, passes, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("prediction was not selected")

    monkeypatch.setattr("trasluz.run.model_between", unexpected)
    reconstruction = Reconstruction(passes=passes, iterations=100, outline_iterations=40)
    done, asked = run_scene(tmp_path, reconstruction)
    stages = {s.name: s.settings for s in done.making.stages}
    assert done.status == "complete"
    assert ("refine" in stages) == ("refine" in passes)
    assert ("fuse" in stages) == ("fusion" in passes)
    assert len(asked) == (2 if "fusion" in passes else 1)
    assert stages["mesh"]["outline_iterations"] == 40
    assert stages["gate_5"]["model_resolution_mm"] == (None if "refine" in passes else MODEL)
