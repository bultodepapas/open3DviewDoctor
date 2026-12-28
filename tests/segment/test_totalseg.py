"""The runner, with a stand-in for the model. No GPU, no weights, no network."""

import json
import os
import sys
import time

import numpy as np
import pytest

from trasluz.core.hashing import sha256_file, verify_sidecar
from trasluz.core.volume import Volume, load_nifti, save_nifti
from trasluz.segment import (
    GridMismatch,
    LicenceRequired,
    SegmentationError,
    Settings,
    UsageStatsEnabled,
    WeightsMissing,
    segment,
    totalseg,
)
from trasluz.segment.settings import require_usage_stats_off

CLASSES = {1: "spleen", 2: "kidney_right", 3: "kidney_left", 5: "liver", 23: "kidney_cyst_left"}


@pytest.fixture
def lab(tmp_path, monkeypatch):
    """A stand-in environment: settings, an input image, and the control file of the fake model."""
    env, home, weights = tmp_path / "env", tmp_path / "home", tmp_path / "weights"
    env.mkdir(), home.mkdir()
    (home / "config.json").write_text(json.dumps({"send_usage_stats": False}))
    for folder in ("full_a", "full_b", "region", "fast"):
        (weights / folder).mkdir(parents=True)
        (weights / folder / "checkpoint_final.pth").write_bytes(folder.encode())
    source = (totalseg._HERE.parents[2] / "tests/segment/fake_totalseg.py").read_text()
    tool = env / "TotalSegmentator"
    tool.write_text(f"#!{sys.executable}\n{source}")
    tool.chmod(0o755)

    info = {
        "versions": {"TotalSegmentator": "0.0-fake", "torch": "0", "nnunetv2": "0", "cuda": None, "python": "3"},
        "gpu": None,
        "task": "total",
        "modality": "CT",
        "licence_required": False,
        "licensed_tasks": ["heartchambers_highres"],
        "classes": dict(CLASSES),
        "snomed": {"liver": "10200004"},
        "weights_dir": str(weights),
        "weights": {
            "full": [
                {"folder": "full_a", "classes": ["spleen", "liver"]},
                {"folder": "full_b", "classes": ["kidney_left", "kidney_right"]},
            ],
            "fast": "fast",
            "region": "region",
            "body": None,
            "full_mm": 1.5,
            "fast_mm": 3.0,
        },
    }
    monkeypatch.setattr(totalseg, "introspect", lambda settings, task: info | {"task": task})

    # Sagittal, negative determinant, tilted: 200 mm of body axis would be too short to split.
    affine = np.array([[0.0, 0.2, -4.4, 40], [1.0, 0, 0, -90], [0.0, -2.0, 0.1, 150], [0, 0, 0, 1]])
    image = Volume(np.random.default_rng(1).integers(0, 500, (20, 160, 6)).astype(np.int16), affine)
    path = tmp_path / "secret-study-name.nii.gz"
    save_nifti(image, path)

    class Lab:
        settings = Settings(tool, sys.executable, home, None, tmp_path / "work")
        volume, volume_path, out = image, path, tmp_path / "out"

        @staticmethod
        def plan(**kw):
            voxels = kw.pop("voxels", {"5": [3, 4, 1], "3": [3, 4, 5], "23": [4, 4, 5]})
            (env / "fake.json").write_text(json.dumps({"voxels": voxels, "slices": image.shape[2], **kw}))

        @staticmethod
        def calls():
            f = env / "calls.jsonl"
            return [json.loads(x) for x in f.read_text().splitlines()] if f.exists() else []

        def run(self, **kw):
            return segment(self.volume_path, self.out, kw.pop("task", "total"), settings=self.settings, **kw)

    lab = Lab()
    lab.info = info
    lab.plan()
    return lab


def test_result_is_on_the_input_grid_and_written_with_hashes(lab):
    r = lab.run()
    assert r.label_map.same_grid(lab.volume)
    assert np.sign(r.label_map.determinant) == np.sign(lab.volume.determinant) != 0
    assert r.label_map.data[3, 4, 1] == 5 and r.label_map.data[3, 4, 5] == 3
    again = load_nifti(r.label_map_path)
    assert again.same_grid(lab.volume) and np.array_equal(again.data, r.label_map.data)
    for p in (r.label_map_path, r.table_path, r.provenance_path):
        verify_sidecar(p)
    assert not r.preview and r.preview_gates() == []
    assert {s.key for s in r.table.structures} == {"liver", "kidney_left"}
    assert r.not_found == ["kidney_right", "spleen"]


def test_the_record_says_how_the_images_were_handed_over_and_keeps_them_to_itself(lab):
    result = lab.run()
    said, tool = result.provenance, result.tool.parameters
    for record in (said, tool):
        assert record["handed_over"] == "filled_along_slice_axis"
        assert record["handed_over_method"] == "cubic"
        assert record["handed_over_spacing_mm"] == pytest.approx(lab.volume.spacing[2] / 3, abs=1e-3)
    assert said["input_sha256"] == sha256_file(lab.volume_path)
    # The images made for the model are gone with the working folder.
    assert {p.name.removesuffix(".sha256") for p in lab.out.iterdir()} == {
        "labels.nii.gz", "structures.json", "provenance.json"
    }
    assert not list(lab.settings.work_dir.iterdir())


def test_disease_classes_are_removed(lab):
    r = lab.run()
    # Decision 23: the class is not shown, and its voxels stay part of the organ they lie in.
    assert r.label_map.data[4, 4, 5] == r.table.by_key("kidney_left").label
    assert 23 not in np.unique(load_nifti(r.label_map_path).data)
    assert "cyst" not in r.table_path.read_text()
    assert not any("cyst" in k for k in r.not_found)


def test_record_holds_the_command_but_no_path_of_the_study(lab):
    p = lab.run().provenance
    text = json.dumps(p)
    assert "secret-study-name" not in text and str(lab.volume_path.parent / "work") not in text
    a = p["attempts"][0]
    assert a["command"][1:5] == ["-i", "<work>/input.nii.gz", "-o", "<work>/output.nii.gz"]
    assert "--ml" in a["command"] and a["returncode"] == 0 and a["wall_s"] > 0
    assert {"vram_used_peak_mb", "ram_peak_mb", "gpu_temp_max_c", "how"} <= set(a)
    assert [w["path"].split("/")[0] for w in p["weights"]] == ["full_a", "full_b"]
    assert p["tool"]["checksum"] == p["weights_sha256"]
    assert p["tool"]["commercial_use"] is True
    assert list((lab.settings.work_dir).iterdir()) == []  # the copy of the image is gone


def test_memory_steps_in_order_and_preview_last(lab):
    lab.plan(oom=["default", "split", "roi_subset", "cpu"])
    r = lab.run(fallback_subset=["liver"])
    assert [a["step"] for a in r.provenance["attempts"]] == ["default", "split", "roi_subset", "cpu", "fast"]
    assert r.preview and r.provenance["model_resolution_mm"] == 3.0
    assert {g.structure for g in r.preview_gates()} == {"liver", "kidney_left"}
    assert r.provenance["weights"][0]["path"].startswith("fast")


def test_split_is_tried_before_anything_of_lower_quality(lab):
    lab.plan(oom=["default"])
    r = lab.run()
    assert r.provenance["step"] == "split" and not r.preview
    assert "--force_split" in lab.calls()[1]


def test_region_subset_uses_only_the_models_it_needs(lab):
    lab.plan(oom=["default", "split"], voxels={"5": [3, 4, 1]})
    r = lab.run(fallback_subset=["liver"])
    assert {w["path"].split("/")[0] for w in r.provenance["weights"]} == {"full_a", "region"}
    assert r.not_found == []  # classes that were not asked for are not listed as missing


def test_short_image_is_not_split(lab):
    short = Volume(lab.volume.data[:, :60], lab.volume.affine)
    save_nifti(short, lab.volume_path)
    lab.plan(oom=["default"])
    r = lab.run()
    assert [a["step"] for a in r.provenance["attempts"]] == ["default", "cpu"]
    assert any(n.startswith("split: left out") for n in r.provenance["steps_left_out"])


def test_memory_asked_for_follows_the_measured_need():
    """Measured on the RTX 3060 Ti: 6458 MB for 32.4 Mvoxel, 3402 MB for the same in three parts."""
    grid = totalseg.ModelGrid(mvoxels=32.4, body_slices=416)
    assert 6458 <= grid.vram_mb() <= 6458 * 1.1
    assert 3402 <= grid.vram_mb(1 / 3 + 40 / 416) <= 3402 * 1.25


def test_grid_at_the_model_resolution(lab):
    # 20 x 160 x 6 voxels of 1 x 2.01 x 4.4 mm; the second axis runs along the body.
    grid = totalseg.ModelGrid.of(lab.volume_path, 1.5)
    assert grid.body_slices == 214
    assert grid.mvoxels == pytest.approx(20 * 160 * 6 * lab.volume.voxel_volume_mm3 / 1.5**3 / 1e6, rel=0.02)


def test_other_failures_do_not_fall_back(lab):
    lab.plan(crash=["default"])
    with pytest.raises(SegmentationError, match="something else"):
        lab.run()
    assert len(lab.calls()) == 1


def test_a_silent_change_to_the_cpu_is_recorded(lab):
    assert lab.run().provenance["device"] == "gpu"
    lab.plan(no_gpu=True)
    assert lab.run().provenance["device"] == "cpu"


def test_no_preview_when_not_allowed(lab):
    lab.plan(oom=["default", "split", "cpu", "fast"])
    with pytest.raises(SegmentationError, match="ran out of memory"):
        lab.run(allow_preview=False)
    assert not any("--fast" in c for c in lab.calls())


@pytest.mark.parametrize("fault", [{"shift_mm": 0.5}, {"crop": True}])
def test_another_grid_is_a_failure(lab, fault):
    lab.plan(**fault)
    with pytest.raises(GridMismatch):
        lab.run()
    assert not lab.out.exists()


def test_unknown_label_is_a_failure(lab):
    lab.plan(voxels={"77": [1, 1, 1]})
    with pytest.raises(SegmentationError, match="77"):
        lab.run()


def test_licensed_tasks_are_refused(lab):
    with pytest.raises(LicenceRequired):
        lab.run(task="heartchambers_highres")
    lab.info["licence_required"] = True
    with pytest.raises(LicenceRequired):
        lab.run()
    assert lab.calls() == []


def test_missing_weights_are_not_downloaded(lab):
    lab.info["weights"]["full"][0]["folder"] = "absent"
    with pytest.raises(WeightsMissing):
        lab.run()
    assert lab.calls() == []


@pytest.mark.parametrize("content", [None, "{", "{}", '{"send_usage_stats": true}', '{"send_usage_stats": 0}'])
def test_refuses_unless_usage_statistics_are_off(lab, content):
    config = lab.settings.totalseg_home / "config.json"
    config.unlink() if content is None else config.write_text(content)
    with pytest.raises(UsageStatsEnabled):
        require_usage_stats_off(lab.settings.totalseg_home)
    with pytest.raises(UsageStatsEnabled):
        lab.run()
    assert lab.calls() == []


def test_settings_name_what_is_missing():
    with pytest.raises(SegmentationError, match="TRASLUZ_SEG_PYTHON"):
        Settings.from_env({"TRASLUZ_TOTALSEG_BIN": "x"})


def test_monitor_stops_a_job_that_takes_too_long(lab, tmp_path):
    import subprocess

    metrics = tmp_path / "m.json"
    monitor = [sys.executable, "-I", str(totalseg._HERE / "_monitor.py"), "--metrics", str(metrics)]
    monitor += ["--log", str(tmp_path / "l"), "--timeout", "0.5", "--"]
    code = subprocess.run([*monitor, sys.executable, "-c", "import time; time.sleep(60)"], check=False).returncode
    assert code == 124 and json.loads(metrics.read_text())["returncode"] == 124


def test_an_interrupted_run_asks_the_job_to_end_before_it_gives_up(tmp_path):
    """The job hears the request (SIGTERM), so the monitor can end the model's processes."""
    import signal
    import threading

    started, heard = tmp_path / "started", tmp_path / "heard"
    job = (
        "import signal, sys, time, pathlib\n"
        f"signal.signal(signal.SIGTERM, lambda *_: (pathlib.Path({str(heard)!r}).write_text('x'), sys.exit(0)))\n"
        f"pathlib.Path({str(started)!r}).write_text('x')\n"
        "time.sleep(60)\n"
    )

    def interrupt():
        while not started.exists():
            time.sleep(0.05)
        os.kill(os.getpid(), signal.SIGINT)  # a real signal: it wakes the waiting call

    # Another test may have left its own handler behind; this one needs the usual one.
    before = signal.signal(signal.SIGINT, signal.default_int_handler)
    try:
        threading.Thread(target=interrupt, daemon=True).start()
        began = time.monotonic()
        with pytest.raises(KeyboardInterrupt):
            totalseg._run_to_the_end([sys.executable, "-c", job], dict(os.environ))
    finally:
        signal.signal(signal.SIGINT, before)
    assert heard.exists()
    assert time.monotonic() - began < 55  # the job would sleep for 60 s if nobody asked it to end
