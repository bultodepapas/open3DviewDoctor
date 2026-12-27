"""The second model for the spine of an MR: its labels, the merge, and every way back to the first."""

import json
import sys

import numpy as np
import pytest

from trasluz.core.hashing import verify_sidecar
from trasluz.core.volume import Volume, load_nifti, save_nifti
from trasluz.explain.facts import table_problem
from trasluz.segment import Settings, segment, totalseg
from trasluz.segment import spine as spine_model
from trasluz.segment.spine import (
    CLASSES,
    OFFSET,
    SpineModelFailed,
    SpineSettings,
    merge,
    names_of,
    to_grid,
)

FIRST = {18: "sacrum", 19: "vertebrae", 20: "intervertebral_discs", 21: "spinal_cord", 23: "aorta", 9: "adrenal_gland_left"}
#: From the table of classes in the README of TotalSpineSeg (read 2026-12-27).
README = {
    1: "spinal_cord", 2: "spinal_canal", 11: "vertebrae_C1", 17: "vertebrae_C7", 21: "vertebrae_T1",
    32: "vertebrae_T12", 41: "vertebrae_L1", 45: "vertebrae_L5", 50: "sacrum",
    63: "intervertebral_disc_C2_C3", 67: "intervertebral_disc_C6_C7", 71: "intervertebral_disc_C7_T1",
    72: "intervertebral_disc_T1_T2", 82: "intervertebral_disc_T11_T12", 91: "intervertebral_disc_T12_L1",
    92: "intervertebral_disc_L1_L2", 95: "intervertebral_disc_L4_L5", 100: "intervertebral_disc_L5_S1",
}  # fmt: skip


def test_numbers_mean_what_the_model_says():
    assert {k: CLASSES[k] for k in README} == README
    assert len(CLASSES) == len(set(CLASSES.values())) == 2 + 25 + 1 + 24
    assert max(CLASSES) + OFFSET <= 255 and OFFSET > 50


def test_last_disc_lies_under_the_sixth_lumbar_vertebra_if_there_is_one():
    assert names_of({0, 45, 100})[100] == "intervertebral_disc_L5_S1"
    assert names_of({45, 46, 100})[100] == "intervertebral_disc_L6_S1"


# -- from the model's grid to the grid of the images ------------------------


def _grids():
    fine = np.eye(4)
    fine[:3, 3] = (-30, -30, -30)
    # Sagittal, tilted by 10 degrees, negative determinant, 0.6 x 0.6 x 4 mm.
    c, s = np.cos(np.radians(10)), np.sin(np.radians(10))
    image = np.eye(4)
    image[:3, 0], image[:3, 1] = np.array([0, c, s]) * 0.6, np.array([0, s, -c]) * 0.6
    image[:3, 2] = (4.0, 0, 0)
    image[:3, 3] = np.array([-24.0, 0, 0]) - image[:3, :2] @ [40, 40]
    return fine, image


def test_a_box_keeps_its_place_and_size_on_a_tilted_grid():
    fine, image = _grids()
    data = np.zeros((60, 60, 60), dtype=np.uint8)
    data[15:45, 20:40, 10:30] = 41  # x -15..15, y -10..10, z -20..0, less half a voxel
    data[15:45, 20:40, 30:36] = 91  # the disc on top touches it
    reference = Volume(np.zeros((80, 80, 13), dtype=np.uint8), image)
    out = to_grid(Volume(data, fine), reference)
    at = reference.index_to_patient(np.argwhere(np.ones(reference.shape, dtype=bool))).reshape(*reference.shape, 3)

    def signed(low, high):
        """Distance from the faces of a box, positive inside."""
        return np.minimum(at - (np.array(low) - 0.5), np.array(high) - 0.5 - at).min(axis=-1)

    body, disc = signed((-15, -10, -20), (15, 10, 0)), signed((-15, -10, 0), (15, 10, 6))
    assert np.all(out[body > 1.0] == 41) and np.all(out[disc > 1.0] == 91)
    assert np.all(out[(body < -1.0) & (disc < -1.0)] == 0)
    both = signed((-15, -10, -20), (15, 10, 6))
    assert np.all(out[both > 1.0] > 0)  # no gap between the two
    for label, mm3 in ((41, 30 * 20 * 20), (91, 30 * 20 * 6)):
        assert np.count_nonzero(out == label) * reference.voxel_volume_mm3 == pytest.approx(mm3, rel=0.12)


def test_nothing_is_labelled_outside_the_model_grid():
    fine, _ = _grids()
    data = np.full((60, 60, 60), 41, dtype=np.uint8)
    far = np.eye(4)
    far[:3, 3] = (-60, -10, -10)
    out = to_grid(Volume(data, fine), Volume(np.zeros((60, 20, 20), dtype=np.uint8), far))
    x = np.arange(60) - 60
    assert not out[x < -31].any() and out[x >= -30].all()


# -- the merge --------------------------------------------------------------


def _two_maps():
    first, second = np.zeros((40, 40, 60), np.uint8), np.zeros((40, 40, 60), np.uint8)
    first[10:30, 10:30, 5:55] = 19
    first[10:30, 10:30, 25:30] = 20
    first[10:30, 30:34, 5:55] = 21
    first[10:30, 4:12, 5:55] = 23  # overlaps the front of the vertebrae
    first[0:3, 0:3, 0:3] = 9  # 27 mm3
    second[10:30, 11:30, 5:25] = 45
    second[10:30, 11:30, 25:30] = 95
    second[10:30, 11:30, 30:50] = 44
    second[10:30, 30:36, 5:50] = 2
    second[18:22, 32:34, 5:50] = 1
    return first, second


def test_merge_follows_its_rules():
    first, second = _two_maps()
    out, classes, record = merge(first, FIRST, second, 1.0)
    names = {classes[i]: np.count_nonzero(out == i) for i in np.unique(out) if i}
    assert set(names) == {
        "aorta", "vertebrae_L4", "vertebrae_L5", "intervertebral_disc_L4_L5", "spinal_canal", "spinal_cord",
    }  # fmt: skip
    assert np.array_equal(out > OFFSET, second > 0)  # a voxel both claim is the spine model's
    assert np.array_equal(out == 23, (first == 23) & (second == 0))
    assert record["replaced"] == ["vertebrae", "intervertebral_discs", "spinal_cord"]
    assert record["specks_left_out_mm3"] == {"adrenal_gland_left": 27.0}
    # The sacrum of the first model stays when the second gives none.
    first[10:30, 10:30, 0:5] = 18
    out, _, record = merge(first, FIRST, second, 1.0)
    assert np.any(out == 18) and "sacrum" not in record["replaced"]


def test_specks_are_left_out_and_never_replace_a_real_outline():
    first, second = _two_maps()
    first[10:30, 10:30, 0:5] = 18  # 2 mL of sacrum, of which the second model saw 8 mm3
    second[10:12, 10:12, 0:2] = 50
    first[33:40, 0:20, 40:50] = 5  # 1.4 mL "of liver", too little of so large an organ
    out, classes, record = merge(first, {**FIRST, 5: "liver"}, second, 1.0)
    assert np.any(out == 18) and "sacrum" not in record["replaced"]
    assert 50 + OFFSET not in classes and not np.any(out == 5)
    assert record["specks_left_out_mm3"] == {"sacrum": 8.0, "adrenal_gland_left": 27.0, "liver": 1400.0}


def test_a_result_that_contradicts_the_first_model_is_refused():
    first, second = _two_maps()
    with pytest.raises(SpineModelFailed, match="covers"):
        merge(first, FIRST, np.roll(second, 20, axis=1), 1.0)
    with pytest.raises(SpineModelFailed, match="found 1 vert"):
        merge(first, FIRST, np.where(second == 44, 0, second), 1.0)


# -- the whole stage, with stand-ins for both models ------------------------


@pytest.fixture
def lab(tmp_path, monkeypatch):
    env, home, weights = tmp_path / "env", tmp_path / "home", tmp_path / "weights"
    data = tmp_path / "spine-data"
    env.mkdir(), home.mkdir()
    (home / "config.json").write_text(json.dumps({"send_usage_stats": False}))
    (weights / "full").mkdir(parents=True)
    (weights / "full" / "checkpoint_final.pth").write_bytes(b"1")
    for step in ("Dataset101_TotalSpineSeg_step1", "Dataset102_TotalSpineSeg_step2"):
        fold = data / "nnUNet/results" / spine_model.WEIGHTS_RELEASE / step / "t/fold_0"
        fold.mkdir(parents=True)
        (fold / "checkpoint_best.pth").write_bytes(step.encode())
    here = totalseg._HERE.parents[2] / "tests/segment"
    for name, source in (("TotalSegmentator", "fake_totalseg.py"), ("totalspineseg", "fake_spine.py")):
        (env / name).write_text(f"#!{sys.executable}\n{(here / source).read_text()}")
        (env / name).chmod(0o755)
    info = {
        "versions": {"TotalSegmentator": "0.0-fake", "torch": "0", "nnunetv2": "0", "cuda": None, "python": "3"},
        "gpu": None,
        "modality": "MR",
        "licence_required": False,
        "licensed_tasks": [],
        "classes": dict(FIRST),
        "snomed": {"aorta": "15825003"},
        "weights_dir": str(weights),
        "weights": {
            "full": [{"folder": "full", "classes": list(FIRST.values())}],
            "fast": "none", "region": "none", "body": None, "full_mm": 1.5, "fast_mm": 3.0,
        },
    }  # fmt: skip
    levels = {1: "sacrum", 2: "vertebrae_L5", 3: "vertebrae_L4"}
    second = info | {
        "classes": levels,
        "weights": {
            "full": [{"folder": "levels", "classes": list(levels.values())}],
            "fast": None, "region": None, "body": None, "full_mm": 1.5, "fast_mm": None,
        },
    }  # fmt: skip
    by_task = {"total_mr": info, "vertebrae_mr": second}
    monkeypatch.setattr(totalseg, "introspect", lambda settings, task: by_task[task] | {"task": task})
    monkeypatch.setenv("TRASLUZ_SPINE_BIN", str(env / "totalspineseg"))
    monkeypatch.setenv("TRASLUZ_SPINE_DATA", str(data))

    # LPS affine with 1 x 1 x 2 mm voxels; the file holds RAS, so x and y change sign there.
    affine = np.diag([1.0, 1.0, 2.0, 1.0])
    image = Volume(np.random.default_rng(1).integers(0, 500, (40, 40, 40)).astype(np.int16), affine)
    path = tmp_path / "secret-study-name.nii.gz"
    save_nifti(image, path)

    class Lab:
        out = tmp_path / "out"
        settings = Settings(env / "TotalSegmentator", sys.executable, home, None, tmp_path / "work")

        @staticmethod
        def plan(first="vertebrae", **spine):
            # The stand-in for the first model sets single voxels; the box below gives them a body.
            voxels = {"19": [20, 20, 20]} if first else {"23": [2, 2, 2]}
            (env / "fake.json").write_text(json.dumps({"voxels": voxels}))
            boxes = {
                "45": [(-30, -30, 10), (-10, -10, 30)],
                "95": [(-30, -30, 30), (-10, -10, 36)],
                "44": [(-30, -30, 36), (-10, -10, 60)],
            }
            (env / "spine.json").write_text(json.dumps({"boxes": boxes} | spine))

        @staticmethod
        def with_second_choice():
            (weights / "levels").mkdir()
            (weights / "levels" / "checkpoint_final.pth").write_bytes(b"2")
            boxes = {"19": [[10, 10, 5], [30, 30, 30]], "20": [[10, 10, 15], [30, 30, 18]]}
            boxes["vertebrae_mr"] = {"2": [[10, 10, 5], [30, 30, 15]], "3": [[10, 10, 18], [30, 30, 30]]}
            (env / "fake.json").write_text(json.dumps({"voxels": {}, "boxes": boxes}))

        def run(self, **kw):
            return segment(path, self.out, "total_mr", settings=self.settings, **kw)

        @staticmethod
        def spine_calls():
            f = env / "spine-calls.jsonl"
            return [json.loads(x) for x in f.read_text().splitlines()] if f.exists() else []

    lab = Lab()
    lab.plan()
    return lab


def test_levels_come_out_as_structures_of_their_own(lab):
    r = lab.run()
    assert {s.key for s in r.table.structures} == {"vertebrae_L4", "vertebrae_L5", "intervertebral_disc_L4_L5"}
    disc = r.table.by_key("intervertebral_disc_L4_L5")
    assert disc.snomed_code == "84020006" and disc.group == "disc"
    assert disc.model.startswith("TotalSpineSeg ")
    assert table_problem(r.table) is None
    # The box of L5 is x and y 10..30 and z 10..30 mm in LPS.
    assert r.label_map.data[20, 20, 10] == r.table.by_key("vertebrae_L5").label
    assert r.label_map.data[20, 20, 25] == r.table.by_key("vertebrae_L4").label
    assert "vertebrae" not in r.not_found
    fine = load_nifti(lab.out / totalseg.SPINE_FILE)
    verify_sidecar(lab.out / totalseg.SPINE_FILE)
    assert fine.spacing == (1.0, 1.0, 1.0) and set(np.unique(fine.data)) == {0, 44, 45, 95}


def test_record_says_which_model_gave_what_and_names_no_path(lab):
    r = lab.run()
    p = json.loads(r.provenance_path.read_text())
    assert p["spine_model"]["used"] and p["spine_model"]["replaced"] == ["vertebrae", "intervertebral_discs"]
    assert set(p["model_by_structure"]) == {s.key for s in r.table.structures} == set(r.models_by_structure())
    assert [t.name for t in r.more_tools] == ["TotalSpineSeg"] and r.more_tools[0].commercial_use
    text = json.dumps(p["spine_model"])
    assert "secret-study-name" not in text and str(lab.out.parent) not in text


def test_without_the_spine_model_the_first_one_stands(lab, monkeypatch):
    monkeypatch.delenv("TRASLUZ_SPINE_BIN")
    r = lab.run()
    assert [s.key for s in r.table.structures] == ["vertebrae"]
    said = r.provenance["spine_model"]
    assert not said["used"] and "TotalSpineSeg: not installed" in said["reason"]
    assert r.more_tools == [] and not (lab.out / totalseg.SPINE_FILE).exists()


def test_second_choice_gives_the_vertebrae_and_the_first_model_keeps_the_rest(lab, monkeypatch):
    lab.with_second_choice()
    monkeypatch.delenv("TRASLUZ_SPINE_BIN")
    r = lab.run()
    assert {s.key for s in r.table.structures} == {"vertebrae_L4", "vertebrae_L5", "intervertebral_discs"}
    assert r.table.by_key("vertebrae_L5").model.endswith("vertebrae_mr")
    assert r.table.by_key("intervertebral_discs").model.endswith("total_mr")
    said = r.provenance["spine_model"]
    assert said["used"] and said["not_used"] == {"TotalSpineSeg": "not installed"}
    assert said["replaced"] == ["vertebrae"] and len(r.more_tools) == 1
    assert list(lab.settings.work_dir.iterdir()) == []


@pytest.mark.parametrize(
    ("plan", "reason"),
    [
        ({"crash": True}, "ended with code 1"),
        ({"boxes": {"45": [(-30, -30, 10), (-10, -10, 30)]}}, "found 1 vertebrae"),
        ({"boxes": {"45": [(-9, -9, 0), (0, 0, 9)], "44": [(-9, -9, 9), (0, 0, 20)]}}, "covers 0%"),
        ({"boxes": {"45": [(-30, -30, 10), (-10, -10, 30)], "200": [(-9, -9, 0), (0, 0, 9)]}}, "not its own"),
    ],
)
def test_a_failure_of_the_spine_model_never_stops_the_run(lab, plan, reason):
    lab.run()
    lab.plan(**plan)
    r = lab.run()
    assert [s.key for s in r.table.structures] == ["vertebrae"]
    said = r.provenance["spine_model"]
    assert not said["used"] and reason in said["reason"] and str(lab.out.parent) not in said["reason"]
    assert not (lab.out / totalseg.SPINE_FILE).exists()  # that of the earlier run is gone


def test_missing_weights_are_never_downloaded(lab, tmp_path):
    for f in (tmp_path / "spine-data").rglob("*.pth"):
        f.unlink()
    r = lab.run()
    assert "weights" in r.provenance["spine_model"]["reason"] and lab.spine_calls() == []


def test_the_spine_model_is_not_asked_when_there_is_no_spine_or_nobody_wants_it(lab):
    assert lab.run(spine="off").provenance["spine_model"]["used"] is False
    lab.plan(first=None)
    assert lab.run().provenance["spine_model"]["reason"] == "the first model found no vertebrae"
    assert lab.spine_calls() == []


def test_settings_need_both_paths():
    assert SpineSettings.from_env({}) is None
    assert SpineSettings.from_env({"TRASLUZ_SPINE_BIN": "/x/totalspineseg"}) is None
    both = {"TRASLUZ_SPINE_BIN": "/x/totalspineseg", "TRASLUZ_SPINE_DATA": "/y"}
    assert SpineSettings.from_env(both).weights_dir.is_relative_to("/y")
