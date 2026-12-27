"""What joins the stages: every warning, stop and limit must reach the report and the model.

The scenes are ellipsoids with known centres in patient millimetres (+x is the patient's
left). Each test here fails when its piece of wiring in ``run.py`` is taken out.
"""

import gzip
import json
from dataclasses import replace

import nibabel as nib
import numpy as np
import pytest
import synthetic_dicom as sd
from pydicom.uid import SecondaryCaptureImageStorage

from trasluz import phantoms
from trasluz.core.gates import GateResult, Outcome
from trasluz.core.hashing import HashMismatch
from trasluz.core.report import FidelityReport, ToolRecord
from trasluz.core.structures import State, Structure, StructureTable, Tier
from trasluz.core.volume import Volume, load_nifti, save_nifti
from trasluz.export import read_glb
from trasluz.ingest import ingest_study
from trasluz.run import run_study
from trasluz.segment import SegmentationResult


def row(label, key, side=None, name=None):
    name = name or key.replace("_", " ")
    return Structure(
        label=label, key=key, clinical_name=name, name_en=name, name_es=name, side=side, model="x"
    )


def report_of(result):
    return FidelityReport.load(result.report_path)


def states(result):
    return {s.key: s.state for s in report_of(result).structures}


def outcomes(gates, check):
    return [g.outcome for g in gates if g.check == check]


def texture(shape):
    """Values that change from one voxel to the next along every axis, as tissue does."""
    i, j, k = np.indices(shape)
    return ((3 * i + 5 * j + 7 * k) % 11).astype(np.int16)


# -- a DICOM scene ------------------------------------------------------------

SIDE_MM = 200.0
KIDNEYS = {
    "kidney_left": ((40, 60, -50), (22, 18, 30)),
    "kidney_right": ((-40, 60, -50), (22, 18, 30)),
}
#: A "liver" smaller than the "spleen", as a model leaves them on a mirrored scan. The
#: names sit on their usual sides, so no hard check of gate 2 fails.
EXCHANGED = {
    "liver": ((-60, 20, 20), (24, 22, 36)),
    "spleen": ((45, -10, 20), (45, 42, 38)),
    **KIDNEYS,
    "block": ((0, -60, -50), (20, 20, 20)),
}


class Scene:
    """Axial DICOM slices of ellipsoids, and the label map that belongs to them."""

    def __init__(self, tmp_path, parts, tags=None, step=2.0, thickness=None, slices=101):
        self.tmp, self.parts = tmp_path, parts
        at = [np.array([-100.0, -100.0, -100.0 + step * k]) for k in range(slices)]
        y, x = np.meshgrid(np.arange(101) * 2.0, np.arange(101) * 2.0, indexing="ij")
        planes = [np.stack([x + p[0], y + p[1], np.full_like(x, p[2])], -1) for p in at]
        pixels = np.stack([self.labels(p) for p in planes]) * 50 + 1000
        pixels = pixels + texture(pixels.shape)
        stack = sd.Slices(pixels.astype(np.int16), at, sd.AXIAL, (2.0, 2.0), thickness or step)
        sd.write_classic(stack, tmp_path / "study", tags or sd.ct())
        index = np.stack(
            np.meshgrid(*(np.arange(n) for n in (101, 101, slices)), indexing="ij"), -1
        )
        affine = np.diag([2.0, 2.0, step, 1.0])
        affine[:3, 3] = -100.0
        grid = Volume(np.zeros(index.shape[:3], np.int16), affine)
        self.label_map = grid.with_data(self.labels(grid.index_to_patient(index)))
        self.table = StructureTable(
            structures=[
                row(n, key, next((s for s in ("left", "right") if s in key), None))
                for n, key in enumerate(parts, 1)
            ]
        )

    def labels(self, points):
        out = np.zeros(points.shape[:-1], np.int16)
        for n, (centre, radii) in enumerate(self.parts.values(), 1):
            out[(((points - centre) / radii) ** 2).sum(-1) <= 1] = n
        return out

    def run(self, label_map=None, **kw):
        save_nifti(label_map or self.label_map, self.tmp / "labels.nii.gz")
        self.table.save(self.tmp / "table.json")
        return run_study(
            self.tmp / "study",
            self.tmp / "out",
            labels_path=self.tmp / "labels.nii.gz",
            table_path=self.tmp / "table.json",
            **kw,
        )


def test_a_gate_2_warning_about_the_study_lowers_what_it_casts_doubt_on(tmp_path):
    result = Scene(tmp_path, EXCHANGED).run()
    report = report_of(result)
    assert result.status == "complete"
    assert outcomes(report.study_gates, "liver_spleen_size") == [Outcome.WARN]
    for key in ("liver", "spleen", "kidney_left", "kidney_right"):
        s = report.structure(key)
        assert s.state is State.CARE, key
        assert outcomes(s.gates, "liver_spleen_size") == [Outcome.WARN]
        assert any("may have been exchanged" in r for r in s.reasons)
    # A structure with no side, which the check does not compare, keeps its state.
    assert report.structure("block").state is State.CONSISTENT


def test_a_gate_1_warning_that_caps_the_tier_is_stated_by_the_tier_not_the_state(tmp_path):
    result = Scene(tmp_path, KIDNEYS, thickness=1.0).run()  # 2 mm apart, 1 mm thick: gaps
    report = report_of(result)
    assert outcomes(report.study_gates, "slices_contiguous") == [Outcome.WARN]
    assert report.best_possible_tier is Tier.B and all(s.tier is Tier.B for s in report.structures)
    # Decision 26: the doubt is in the tier; it is not repeated as "check with care" everywhere.
    assert set(states(result).values()) == {State.CONSISTENT}
    assert all(outcomes(s.gates, "slices_contiguous") == [] for s in report.structures)


# -- where left and right come from (decision 24) ---------------------------------


def test_original_images_rest_on_the_scanners_record(tmp_path):
    result = Scene(tmp_path, KIDNEYS).run()
    limits = report_of(result).acquisition.limits
    assert "sides_from_scanner_record" in limits and "sides_unconfirmed" not in limits
    assert set(states(result).values()) == {State.CONSISTENT}


def _capture():
    tags = sd.ct()
    tags.sop_class = SecondaryCaptureImageStorage
    return tags


@pytest.mark.parametrize(
    "tags",
    [
        lambda: sd.ct(ImageType=["DERIVED", "PRIMARY"]),
        lambda: sd.ct(ImageType=["ORIGINAL", "SECONDARY"]),
        lambda: sd.ct(ImageType=None),
        _capture,
    ],
    ids=["derived", "secondary", "not stated", "secondary capture"],
)
def test_images_not_straight_from_a_scanner_do_not_vouch_for_sides(tmp_path, tags):
    scene = Scene(tmp_path, KIDNEYS | {"block": EXCHANGED["block"]}, tags())
    report = report_of(scene.run())
    assert "sides_unconfirmed" in report.acquisition.limits
    assert "sides_from_scanner_record" not in report.acquisition.limits
    for s in report.structures:
        expected = [] if s.side is None else [Outcome.WARN]
        assert outcomes(s.gates, "laterality_unverified") == expected
    assert report.structure("kidney_left").state is State.CARE


@pytest.mark.parametrize("image_type", ["ORIGINAL", "DERIVED"])
@pytest.mark.parametrize(("tip", "confirmed"), [(20.0, True), (0.0, False), (-20.0, False)])
def test_only_a_whole_heart_that_passes_settles_the_sides(
    tmp_path, monkeypatch, image_type, tip, confirmed
):
    monkeypatch.setattr("trasluz.verify.orientation.heart_tip_offset", lambda points: tip)
    parts = KIDNEYS | {"heart": ((0, -20, 40), (30, 30, 40))}
    result = Scene(tmp_path, parts, sd.ct(ImageType=[image_type, "PRIMARY"])).run()
    assert (result.status == "stopped") is (tip == -20.0)
    limits = set(report_of(result).acquisition.limits)
    source = "sides_from_scanner_record" if image_type == "ORIGINAL" else "sides_unconfirmed"
    assert limits & {"sides_from_scanner_record", "sides_unconfirmed"} == (
        set() if confirmed else {source}
    )


# -- stops and states --------------------------------------------------------------


def test_a_gate_2_stop_ends_the_run_without_a_model(tmp_path):
    scene = Scene(tmp_path, KIDNEYS)
    mirrored = scene.label_map.with_data(scene.label_map.data[::-1].copy())
    result = scene.run(mirrored)
    assert (result.status, result.exit_code, result.glb_path) == ("stopped", 2, None)
    assert "paired_sides" in result.reason
    assert not (result.out_dir / "model.glb").exists()
    assert set(states(result).values()) == {State.NOT_RELIABLE}


def _phantom_run(tmp_path, phantom, **kw):
    (tmp_path / "study").mkdir()
    save_nifti(phantom.image, tmp_path / "study" / "image.nii.gz")
    save_nifti(phantom.labels, tmp_path / "labels.nii.gz")
    phantom.table.save(tmp_path / "table.json")
    given = {"labels_path": tmp_path / "labels.nii.gz", "table_path": tmp_path / "table.json"}
    return run_study(tmp_path / "study", tmp_path / "out", **(given | kw))


def test_a_gate_5_failure_hides_the_structure(tmp_path, monkeypatch):
    from trasluz import run

    real = run.check_roundtrips

    def failing(items, *args, **kw):
        checked = real(items, *args, **kw)
        found = checked["block"]
        bad = GateResult(
            gate=5, check="x", kind="hard", outcome=Outcome.FAIL, structure="block", message="m"
        )
        return {**checked, "block": replace(found, gates=[*found.gates, bad])}

    monkeypatch.setattr(run, "check_roundtrips", failing)
    result = _phantom_run(tmp_path, phantoms.chiral_block())
    assert states(result)["block"] is State.NOT_RELIABLE
    assert states(result)["marker_anterior"] is State.CONSISTENT
    nodes, _ = read_glb(result.glb_path)
    assert "block" not in nodes and "marker_anterior" in nodes


@pytest.mark.parametrize("preview", [True, False])
def test_the_fast_preview_lowers_every_structure(tmp_path, monkeypatch, preview):
    phantom = phantoms.sphere()

    def fake(volume_path, out_dir, task, *, allow_preview):
        out_dir.mkdir()
        save_nifti(phantom.labels, out_dir / "labels.nii.gz")
        phantom.table.save(out_dir / "structures.json")
        return SegmentationResult(
            label_map=phantom.labels,
            table=phantom.table,
            tool=ToolRecord(name="fake", version="0", role="segmentation"),
            provenance={"model_resolution_mm": 3.0},
            label_map_path=out_dir / "labels.nii.gz",
            table_path=out_dir / "structures.json",
            provenance_path=out_dir / "provenance.json",
            preview=preview,
        )

    monkeypatch.setattr("trasluz.segment.segment", fake)
    result = _phantom_run(tmp_path, phantom, labels_path=None, table_path=None, task="total")
    s = report_of(result).structure("sphere")
    assert s.state is (State.CARE if preview else State.CONSISTENT)
    assert outcomes(s.gates, "segmentation_preview") == ([Outcome.WARN] if preview else [])


def test_a_cut_structure_is_marked_in_the_report_and_in_the_model(tmp_path):
    whole = phantoms.chiral_block()
    crop = slice(0, 50)  # the block ends at index 58, every marker before 50
    cut = replace(
        whole,
        image=Volume(whole.image.data[crop].copy(), whole.image.affine),
        labels=Volume(whole.labels.data[crop].copy(), whole.labels.affine),
    )
    result = _phantom_run(tmp_path, cut)
    report = report_of(result)
    assert len(report.structures) > 1
    nodes, _ = read_glb(result.glb_path)
    for s in report.structures:
        assert s.touches_scan_edge is (s.key == "block"), s.key
        assert nodes[s.key].extras["partial"] is (s.key == "block"), s.key


# -- files that do not belong together ----------------------------------------------


def test_labels_on_another_grid_are_refused(tmp_path):
    phantom = phantoms.sphere()
    affine = phantom.labels.affine.copy()
    affine[0, 3] += 1.0
    with pytest.raises(ValueError, match="not on the grid of the image"):
        _phantom_run(tmp_path, replace(phantom, labels=Volume(phantom.labels.data, affine)))


def test_a_volume_that_changed_after_ingest_is_not_used(tmp_path, monkeypatch):
    def tampered(source, out_dir, **kw):
        study = ingest_study(source, out_dir, **kw)
        ((_, stack),) = study.stacks()
        path = out_dir / stack.volume_file
        img = nib.load(path)
        data = np.asanyarray(img.dataobj).copy()
        data[0, 0, 0] += 1
        nib.save(nib.Nifti1Image(data, img.affine, img.header), path)
        return study

    monkeypatch.setattr("trasluz.run.ingest_study", tampered)
    with pytest.raises(HashMismatch):
        _phantom_run(tmp_path, phantoms.sphere())


# -- tier and scale -------------------------------------------------------------------


@pytest.mark.parametrize(("step", "thin"), [(1.25, True), (1.26, False)])
def test_the_limit_of_tier_a(tmp_path, step, thin):
    slices = sd.regular(n=40, rows=40, cols=40, spacing=(1.0, 1.0), step=step, thickness=step)
    sd.write_classic(slices, tmp_path / "study", sd.ct())
    affine = np.diag([1.0, 1.0, step, 1.0])
    affine[:3, 3] = (-30, -40, 50)
    data = np.zeros((40, 40, 40), np.int16)
    data[10:30, 10:30, 10:30] = 1
    save_nifti(Volume(data, affine), tmp_path / "labels.nii.gz")
    StructureTable(structures=[row(1, "block")]).save(tmp_path / "table.json")
    result = run_study(
        tmp_path / "study",
        tmp_path / "out",
        labels_path=tmp_path / "labels.nii.gz",
        table_path=tmp_path / "table.json",
    )
    report = report_of(result)
    assert report.best_possible_tier is (Tier.A if thin else Tier.B)
    assert report.structure("block").tier is report.best_possible_tier
    assert ("thick_slices" in report.acquisition.limits) is not thin


def _block(n=60):
    data = np.zeros((n,) * 3, np.int16)
    data[18:42, 18:42, 18:42] = 1
    return Volume(data, np.eye(4))


BLOCK = StructureTable(structures=[row(1, "block")])


def _nifti_run(tmp_path, image, labels, table=BLOCK, unit="mm"):
    (tmp_path / "study").mkdir()
    save_nifti(image, tmp_path / "study" / "i.nii.gz")
    if unit != "mm":
        img = nib.load(tmp_path / "study" / "i.nii.gz")
        img = nib.Nifti1Image(np.asanyarray(img.dataobj), img.affine, img.header)
        img.header.set_xyzt_units(unit)
        nib.save(img, tmp_path / "study" / "i.nii.gz")
    save_nifti(labels, tmp_path / "labels.nii.gz")
    table.save(tmp_path / "table.json")
    return run_study(
        tmp_path / "study",
        tmp_path / "out",
        labels_path=tmp_path / "labels.nii.gz",
        table_path=tmp_path / "table.json",
    )


def test_a_resampled_nifti_is_not_called_measured_at_its_voxel_size(tmp_path):
    labels = _block()
    image = labels.data * 100 + texture(labels.shape)
    repeated = np.repeat(image[:, :, ::5], 5, axis=2)  # every slice five times
    report = report_of(_nifti_run(tmp_path, labels.with_data(repeated), labels))
    assert report.best_possible_tier is Tier.B
    assert report.structure("block").tier is Tier.B
    assert "acquisition_not_stated" in report.acquisition.limits
    assert report.structure("block").state is State.CONSISTENT  # the tier says it, not the state


def test_no_size_is_stated_without_a_confirmed_scale(tmp_path):
    labels = _block()
    image = labels.with_data(labels.data * 100 + texture(labels.shape))
    result = _nifti_run(tmp_path, image, labels, unit="micron")
    report = report_of(result)
    assert "scale_unconfirmed" in report.acquisition.limits
    block = report.structure("block")
    assert block.volume_mm3 is None and block.state is State.CARE
    for audience in ("patient", "clinician"):
        text = (result.out_dir / f"explanation-{audience}.json").read_text(encoding="utf-8")
        assert "cm³" not in text and " mm" not in text
        assert "no sizes are given" in text


# -- cut where the image data ends (decision 21) ----------------------------------------


def test_a_structure_cut_by_empty_slices_is_partial(tmp_path):
    labels = _block()
    labels.data[:, :, 30:] = 0
    image = 100 + texture(labels.shape) + 50 * labels.data
    image[:, :, 30:] = 0  # the scan ends here; the grid goes on
    report = report_of(_nifti_run(tmp_path, labels.with_data(image), labels))
    block = report.structure("block")
    assert block.touches_scan_edge is True and block.state is State.CARE


@pytest.mark.parametrize("cut", [True, False])
def test_a_structure_cut_by_a_round_field_of_view_is_partial(tmp_path, cut):
    labels = _block()
    x, y = np.meshgrid(np.arange(60), np.arange(60), indexing="ij")
    # The block reaches index 18 to 41. A radius of 15 cuts its corners, one of 25 does not.
    outside = (x - 29.5) ** 2 + (y - 29.5) ** 2 > (15 if cut else 25) ** 2
    labels.data[outside] = 0
    image = 100 + texture(labels.shape) + 50 * labels.data
    image[outside] = -2000
    report = report_of(_nifti_run(tmp_path, labels.with_data(image), labels))
    assert report.structure("block").touches_scan_edge is cut


def test_an_object_alone_on_an_empty_background_is_whole(tmp_path):
    labels = _block()
    report = report_of(_nifti_run(tmp_path, labels.with_data(labels.data * 100), labels))
    assert report.structure("block").touches_scan_edge is False


# -- the structure table ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("bad", "word"),
    [
        (row(1, "block", name="lung tumor"), "tumor"),
        (row(1, "lung_tumor", name="block"), "tumor"),
        (row(1, "block").model_copy(update={"group": "tumor"}), "tumor"),
        (row(1, "kidney_left", side="right", name="kidney"), "kidney"),
        (row(1, "kidney_left", side=None, name="kidney"), "kidney"),
        (row(1, "kidney", side="left", name="right kidney"), "kidney"),
    ],
    ids=["name", "key", "group", "side", "side left out", "name against side"],
)
def test_an_unfit_structure_table_is_refused_before_any_check(tmp_path, bad, word):
    labels = _block()
    image = labels.with_data(labels.data * 100)
    result = _nifti_run(tmp_path, image, labels, StructureTable(structures=[bad]))
    assert (result.status, result.report_path, result.glb_path) == ("refused", None, None)
    assert "label 1" in result.reason and word not in result.reason
    for path in (tmp_path / "out").rglob("*"):
        assert not path.is_file() or word.encode() not in path.read_bytes(), path.name


# -- a stack named by hand -------------------------------------------------------------


def _named(tmp_path, stack_id, **extra):
    tags = sd.ct(**{k: v for k, v in extra.items() if k != "Modality"})
    tags.modality = extra.get("Modality", "CT")
    scene = Scene(tmp_path, {"block": EXCHANGED["block"]}, tags)
    return scene.run(stack_id=stack_id)


@pytest.mark.parametrize(
    "extra", [{"SeriesDescription": "SCOUT"}, {"ImageType": ["ORIGINAL", "PRIMARY", "MIP"]}]
)
def test_a_planning_view_or_projection_is_refused_even_when_named(tmp_path, extra):
    result = _named(tmp_path, "s01-1", **extra)
    assert (result.status, result.glb_path) == ("refused", None)
    assert "localizer" in result.reason or "computed from another series" in result.reason


def test_naming_a_stack_the_rules_left_out_is_recorded_and_lowers_the_state(tmp_path):
    result = _named(tmp_path, "s01-1", Modality="OT")
    report = report_of(result)
    assert result.status == "complete" and "chosen by hand" in result.reason
    (gate,) = [g for g in report.study_gates if g.check == "chosen_by_hand"]
    assert gate.outcome is Outcome.WARN and "Only CT and MR series" in gate.message
    assert "chosen_by_hand" in report.acquisition.limits
    assert states(result) == {"block": State.CARE}


def test_naming_the_stack_the_rules_chose_is_no_override(tmp_path):
    result = _named(tmp_path, "s01-1")
    assert states(result) == {"block": State.CONSISTENT}
    assert "chosen_by_hand" not in report_of(result).acquisition.limits


def test_an_unknown_stack_is_refused(tmp_path):
    result = _named(tmp_path, "nope")
    assert result.status == "refused" and "nope" not in result.reason


# -- every gate is accounted for -----------------------------------------------------------


@pytest.mark.parametrize("stopped", [False, True])
def test_all_seven_gates_are_in_the_report(tmp_path, stopped):
    scene = Scene(tmp_path, KIDNEYS)
    labels = scene.label_map
    result = scene.run(labels.with_data(labels.data[::-1].copy()) if stopped else None)
    report = report_of(result)
    assert (result.status == "stopped") is stopped
    found = [*report.study_gates, *(g for s in report.structures for g in s.gates)]
    assert {g.gate for g in found} == set(range(1, 8))
    not_run = {4, 6, 7} | ({5} if stopped else set())
    for n in not_run:
        assert {g.outcome for g in found if g.gate == n} == {Outcome.NOT_RUN}, n
    text = json.loads((result.out_dir / "explanation-clinician.json").read_text(encoding="utf-8"))
    acquisition = next(s for s in text["segments"] if s["section"] == "acquisition")
    assert "independent second model: not run" in acquisition["text"]["en"]


# -- what an earlier run left in the folder ----------------------------------------------------


def test_a_run_stopped_by_a_gate_keeps_nothing_of_an_earlier_one(tmp_path):
    scene = Scene(tmp_path, KIDNEYS)
    first = scene.run()
    assert first.status == "complete" and first.glb_path.exists()
    second = scene.run(scene.label_map.with_data(scene.label_map.data[::-1].copy()))
    assert second.status == "stopped"
    assert not (tmp_path / "out" / "model.glb").exists()
    assert not (tmp_path / "out" / "mesh" / "meshes.json").exists()


def test_a_refused_run_keeps_nothing_of_an_earlier_one(tmp_path):
    first = _nifti_run(tmp_path, _block().with_data(_block().data * 100), _block())
    assert first.status == "complete"
    (tmp_path / "empty").mkdir()
    assert run_study(tmp_path / "empty", tmp_path / "out").status == "refused"
    left = {p.relative_to(tmp_path / "out").as_posix() for p in (tmp_path / "out").rglob("*")}
    for name in (
        "explanation-patient.json",
        "explanation-clinician.json",
        "segment/labels.nii.gz",
        "segment/structures.json",
        "ingest/study.json",
        "mesh/meshes.json",
    ):
        assert name not in left


def test_the_label_map_of_an_earlier_run_can_be_used_again(tmp_path):
    first = _nifti_run(tmp_path, _block().with_data(_block().data * 100), _block())
    kept = first.out_dir / "segment"
    again = run_study(
        tmp_path / "study",
        first.out_dir,
        labels_path=kept / "labels.nii.gz",
        table_path=kept / "structures.json",
    )
    assert again.status == "complete"


def test_header_text_of_a_label_map_does_not_reach_the_run_folder(tmp_path):
    labels = _block()
    _nifti_run(tmp_path, labels.with_data(labels.data * 100), labels)
    img = nib.load(tmp_path / "labels.nii.gz")
    named = nib.Nifti1Image(np.asanyarray(img.dataobj), img.affine, img.header)
    named.header["descrip"] = b"CANARY^NAME"
    nib.save(named, tmp_path / "named.nii.gz")
    run_study(
        tmp_path / "study",
        tmp_path / "again",
        labels_path=tmp_path / "named.nii.gz",
        table_path=tmp_path / "table.json",
    )
    maps = list((tmp_path / "again").rglob("*.nii.gz"))
    assert tmp_path / "again" / "segment" / "labels.nii.gz" in maps
    for path in maps:
        assert b"CANARY" not in gzip.decompress(path.read_bytes()), path.name


# -- filling in between thick slices ------------------------------------------------------------


def test_surfaces_of_thick_slices_come_from_the_filled_map_and_are_checked_on_the_scan(
    tmp_path, monkeypatch
):
    from trasluz import run
    from trasluz.mesh import build_meshes, load_mesh_set

    checked_on = []
    real = run.check_roundtrips

    def watched(mesh, labels, *args, **kw):
        checked_on.append(labels)
        return real(mesh, labels, *args, **kw)

    monkeypatch.setattr(run, "check_roundtrips", watched)
    phantom = phantoms.sphere(radius=20.0, spacing=(0.5, 0.5, 4.4))
    result = _phantom_run(tmp_path, phantom)
    assert result.status == "complete"

    def error(mesh):  # mean distance to the true sphere of 20 mm around the origin
        return np.abs(np.linalg.norm(mesh.points, axis=1) - 20.0).mean()

    made = load_mesh_set(result.out_dir / "mesh").meshes["sphere"].display
    slabs = build_meshes(phantom.labels, phantom.table).meshes["sphere"].display
    assert error(made) < error(slabs)
    filled = load_nifti(result.out_dir / "prepare" / "labels.nii.gz")
    assert checked_on and all(labels.same_grid(phantom.labels) for labels in checked_on)
    assert not filled.same_grid(phantom.labels)
    # The volume stays the one counted on the scan's own grid.
    voxels = np.count_nonzero(phantom.labels.data) * phantom.labels.voxel_volume_mm3
    assert report_of(result).structure("sphere").volume_mm3 == pytest.approx(voxels)


def test_a_filled_map_that_changes_a_measured_slice_stops_the_run(tmp_path, monkeypatch):
    from trasluz import run

    real = run.interpolate_files

    def damaged(labels_path, out_dir, **kw):
        record = real(labels_path, out_dir, **kw)
        filled = load_nifti(out_dir / "labels.nii.gz")
        data = filled.data.copy()
        plane = record.measured_output_slices[len(record.measured_output_slices) // 2]
        data[0, 0, plane] = 1
        save_nifti(filled.with_data(data), out_dir / "labels.nii.gz")
        return record

    monkeypatch.setattr(run, "interpolate_files", damaged)
    result = _phantom_run(tmp_path, phantoms.sphere(spacing=(0.5, 0.5, 4.4)))
    assert (result.status, result.glb_path) == ("stopped", None)
    assert outcomes(report_of(result).study_gates, "measured_slices_unchanged") == [Outcome.FAIL]
    assert states(result) == {"sphere": State.NOT_RELIABLE}
