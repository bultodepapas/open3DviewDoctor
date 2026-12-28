"""From an upload to a result: limits, the queue, and what happens when something breaks."""

import json
import os
import signal
import socket
import zipfile
from io import BytesIO
from pathlib import Path

import pytest
from app_helpers import fake_blender, give_labels, phantom_files, stop, until, zipped

from trasluz.app.job import earlier_outputs
from trasluz.app.uploads import KEEP_FREE_BYTES
from trasluz.ingest.discover import Limits

STATEMENT = {"kind": "synthetic", "allowed": True}


# -- uploads -----------------------------------------------------------------------------------------


def test_limits_hold_while_files_arrive(start):
    page = start(worker=False, limits=Limits(max_files=2, max_total_bytes=1000))
    study = page.ok("POST", "studies", STATEMENT)["id"]
    put = lambda n, data: page.ask("PUT", f"studies/{study}/files/{n}", data)
    assert put(0, b"x" * 600)[0] == 200
    assert put(1, b"x" * 401) == (409, {"error": "too_large"})
    assert put(2, b"x") == (409, {"error": "too_many_files"})
    assert put(0, b"x" * 900)[0] == 200  # in place of the first one
    upload = page.app.store.folder(study) / "upload"
    assert [(p.name, p.stat().st_size) for p in upload.iterdir()] == [("000000", 900)]


def test_a_full_disk_is_left_alone(start):
    page = start(worker=False)
    page.app.uploads._free_bytes = lambda _: KEEP_FREE_BYTES + 10
    study = page.ok("POST", "studies", STATEMENT)["id"]
    assert page.ask("PUT", f"studies/{study}/files/0", b"x" * 11) == (409, {"error": "disk_full"})


def test_an_upload_is_queued_only_when_it_is_whole(start):
    page = start(worker=False)
    study = page.ok("POST", "studies", STATEMENT)["id"]
    assert page.ask("POST", f"studies/{study}/finish", {"files": 0}) == (
        409,
        {"error": "incomplete"},
    )
    page.ask("PUT", f"studies/{study}/files/1", b"second")
    assert page.ask("POST", f"studies/{study}/finish", {"files": 2})[1] == {"error": "incomplete"}
    page.ask("PUT", f"studies/{study}/files/0", b"first")
    assert page.ok("POST", f"studies/{study}/finish", {"files": 2})["state"] == "queued"
    assert page.ask("PUT", f"studies/{study}/files/2", b"late")[1] == {"error": "not_uploading"}


def test_a_broken_connection_leaves_no_file(start):
    page = start(worker=False)
    study = page.ok("POST", "studies", STATEMENT)["id"]
    with socket.create_connection(page.app.server_address) as s:
        s.sendall(
            f"PUT /api/studies/{study}/files/0 HTTP/1.1\r\nHost: localhost\r\nContent-Length: 99\r\n"
            f"Cookie: {page.cookie}\r\nX-CSRF-Token: {page.csrf}\r\n\r\nhalf".encode()
        )
    upload = page.app.store.folder(study) / "upload"
    until(lambda: page.app.uploads._sizes.get(study) == {})
    assert list(upload.iterdir()) == []


@pytest.mark.parametrize(
    "files",
    [
        [b"this is not an image"],
        [zipped({"../../../escaped.dcm": b"x" * 200, "/tmp/escaped.dcm": b"x" * 200})],
        [zipped({"zeros.dcm": b"\0" * 300_000_000})],
        [b"\0" * 128 + b"DICM", b"text"],
    ],
    ids=["text", "path", "bomb", "headers-only"],
)
def test_files_that_are_no_study_are_refused_and_stay_inside(start, tmp_path, files):
    page = start()
    study = page.upload(*files)
    ended = page.wait(study, "refused", "failed")
    assert ended["state"] == "refused"
    assert ended["error"] == {"kind": "study_unreadable"} or ended["result"]["status"] == "refused"
    assert not ended["viewer"] and ended["downloads"] == {}
    assert not list(tmp_path.rglob("escaped*"))


# -- a whole job -------------------------------------------------------------------------------------


@pytest.mark.parametrize("packed", [False, True], ids=["nifti", "zip"])
def test_from_upload_to_result_without_blender_or_provider(start, tmp_path, packed):
    page = start(worker=False)
    image, labels, table = phantom_files(tmp_path / "phantom")
    data = zipped({"a/scan.nii.gz": image.read_bytes()}) if packed else image.read_bytes()
    study = page.upload(data)
    give_labels(page.app, study, labels, table)
    page.app.start_worker()
    ended = page.wait(study, "complete", "failed", "refused")
    assert ended["state"] == "complete", ended
    assert ended["pictures"] == {"state": "skipped", "reason": "no_blender"}
    assert ended["result"]["has_3d_model"] and ended["viewer"]
    assert set(ended["downloads"]) == {"model.glb", "fidelity-report.json"}
    assert {"ingest", "mesh", "levels"} <= set(ended["seconds"])

    report = page.ok("GET", f"studies/{study}/report?measurements=1")
    assert len(report["structures"]) == report["structures_in_report"] == 4
    assert set(report["summary"]) == {"en", "es"} and report["measurements"]
    status, headers, glb = page.raw("GET", f"/api/studies/{study}/download/model.glb")
    assert status == 200 and glb[:4] == b"glTF"
    assert headers["Content-Disposition"] == 'attachment; filename="model.glb"'
    manifest = json.loads(page.raw("GET", f"/view/{study}/study/manifest.json")[2])
    assert "levels/lod2.glb" in manifest["files"] and manifest["withheld"] == []
    assert page.raw("GET", f"/view/{study}/study/levels/lod2.glb")[2][:4] == b"glTF"
    assert page.raw("GET", f"/api/studies/{study}/download/pictures.zip")[0] == 404
    assert page.ok("GET", f"studies/{study}/chat")["state"] == "no_provider"
    assert page.ask(
        "POST", f"studies/{study}/chat", {"text": "?", "language": "en", "audience": "patient"}
    ) == (
        409,
        {"error": "no_provider"},
    )
    events = [
        json.loads(x)["event"] for x in (page.app.data / "audit.jsonl").read_text().splitlines()
    ]
    assert ["upload_finished", "job_started", "job_ended"] == [
        e for e in events if e in ("upload_finished", "job_started", "job_ended")
    ]
    assert events.count("download") == 1 and "server_error" not in events


def test_pictures_come_from_reviewed_templates(start, tmp_path, monkeypatch):
    monkeypatch.setenv("TRASLUZ_BLENDER", str(fake_blender(tmp_path)))
    page = start()
    study = page.ok("POST", "studies/example")["id"]
    ended = page.wait(study, "complete", "failed")
    assert ended["pictures"] == {"state": "made"}, ended
    orders = page.ok("GET", f"studies/{study}/pictures")["orders"]
    # As in an atlas and, because the images it was made from are there, cut open.
    assert [(o["drawing"], o["look"], [p["file"] for p in o["pictures"]]) for o in orders] == [
        ("look", "atlas", ["left.png"]),
        ("look", "cutaway", ["left.png"]),
    ]
    job = orders[0]["job_id"]
    assert (
        page.raw("GET", f"/api/studies/{study}/pictures/{job}/left.png")[2] == b"\x89PNG left.png"
    )
    assert page.raw("GET", f"/api/studies/{study}/pictures/{job}/superior.png")[0] == 404
    _, _, archive = page.raw("GET", f"/api/studies/{study}/download/pictures.zip")
    names = zipfile.ZipFile(BytesIO(archive)).namelist()
    assert "01-atlas-left.png" in names and len(names) == 3 and "NOTICE.txt" in names


def test_a_person_orders_a_picture(start, tmp_path, monkeypatch):
    monkeypatch.setenv("TRASLUZ_BLENDER", str(fake_blender(tmp_path)))
    page = start()
    study = page.ok("POST", "studies/example")["id"]
    page.wait(study, "complete")
    until(lambda: page.study(study)["pictures"]["state"] == "made")
    address = f"studies/{study}/runs/1/pictures"
    before = page.ok("GET", address)
    assert before["can_draw"] is True
    first, *_ = page.ok("GET", f"studies/{study}/report")["structures"]
    lit = {
        "tool": "render_look", "look": "lantern", "views": ["anterior_left"],
        "focus": [first["id"]], "close": [first["id"]], "language": "es",
    }  # fmt: skip
    order = page.ok("POST", address, lit)
    assert (order["status"], order["look"], order["focus"]) == ("queued", "lantern", [first["id"]])

    def made():
        orders = page.ok("GET", address)["orders"]
        return all(o["status"] == "rendered" for o in orders) and orders

    *earlier, new = until(made)
    assert earlier == before["orders"] and new["job_id"] == order["job_id"]
    assert [p["file"] for p in new["pictures"]] == ["anterior_left.png"]
    path = f"/api/{address}/{new['job_id']}/anterior_left.png"
    assert page.raw("GET", path)[2] == b"\x89PNG anterior_left.png"
    page.ok("POST", address, {"tool": "render_turntable"})
    until(lambda: (o := made()) and len(o) == 4)

    refused = [
        (lit | {"focus": []}, 409),  # nothing to light
        (lit | {"look": "x-ray"}, 409),
        (lit | {"tool": "build_model"}, 400),  # not a picture
        (lit | {"model": "ai_version"}, 409),  # there is none
        (lit | {"report_id": "rp_0000000000000000"}, 200),  # it is always this run's
        ({"look": "atlas"}, 400),
    ]
    for body, status in refused:
        assert page.ask("POST", address, body)[0] == status, body
    monkeypatch.setenv("TRASLUZ_BLENDER", str(tmp_path / "gone"))
    status, said = page.ask("POST", address, lit)
    assert (status, said["error"]) == (409, "no_blender")
    assert page.ok("GET", address)["can_draw"] is False


def test_results_are_still_there_after_the_data_directory_moved(start, tmp_path, monkeypatch):
    monkeypatch.setenv("TRASLUZ_BLENDER", str(fake_blender(tmp_path)))
    page = start()
    study = page.ok("POST", "studies/example")["id"]
    page.wait(study, "complete")
    until(lambda: page.study(study)["pictures"]["state"] == "made")
    report = page.ok("GET", f"studies/{study}/report")
    orders = page.ok("GET", f"studies/{study}/pictures")["orders"]
    stop(page.app)
    moved = page.app.data.rename(tmp_path / "elsewhere")
    page = start(moved)
    assert page.ok("GET", f"studies/{study}/report") == report
    assert page.ok("GET", f"studies/{study}/pictures")["orders"] == orders and orders
    assert page.raw("GET", f"/api/studies/{study}/download/pictures.zip")[0] == 200


def test_a_study_stopped_by_a_check_says_why(start):
    from trasluz.app.files import now
    from trasluz.tools.admin import add_phantom, swapped_trunk

    page = start(worker=False)
    store = page.app.store
    study = store.create("synthetic").id
    store.set_up_workspace(study, add_phantom(store.folder(study), "b", swapped_trunk()))
    store.update(study, state="queued", queued=now())
    page.app.start_worker()
    ended = page.wait(study, "stopped", "complete", "failed")
    assert ended["state"] == "stopped" and not ended["result"]["has_3d_model"]
    assert ended["result"]["reasons"] and ended["result"]["next_step"]["es"]
    assert ended["pictures"] is None and "model.glb" not in ended["downloads"]
    assert page.ok("GET", f"studies/{study}/report")["structures"]
    # A person may look past the stop, and must say so.
    assert page.ask("POST", f"studies/{study}/again", {})[1] == {"error": "stopped_by_a_check"}
    first = _run_record(store, study)
    page.ok("POST", f"studies/{study}/again", {"after_stop": True})
    again = page.wait(study, "stopped", "complete", "failed")
    assert again["state"] == "stopped" and _run_record(store, study)["started"] > first["started"]
    # The tool layer has nothing left to ask: its own question about a new run never comes up.
    assert "note" not in again["result"] and "new_run_approval_id" not in again["result"]


def _run_record(store, study):
    workspace = store.workspace(study)
    (record,) = [r for key in workspace.studies() for r in workspace.runs(key)]
    return record.model_dump(mode="json")


def test_the_stage_comes_from_the_files_that_are_there(start):
    page = start(worker=False)
    store, results = page.app.store, page.app.results
    study = store.create("public", "CT")
    study = store.update(study.id, state="running")
    out = store.folder(study.id) / "private" / "runs" / "r" / "out"
    assert results.stage(study) == "read"
    seen = []
    for name in (
        "ingest/study.json.sha256",
        "segment/structures.json.sha256",
        "mesh/meshes.json",
        "fidelity-report.json.sha256",
        "levels/levels.json",
        "run.json.sha256",
    ):
        (out / name).parent.mkdir(parents=True, exist_ok=True)
        (out / name).touch()
        seen.append(results.stage(study))
    assert seen == ["segment", "surface", "check", "levels", "export", "pictures"]
    (out / "levels/levels.json").unlink()  # a run without a model writes none
    assert results.stage(study) == "pictures"


def test_without_a_segmentation_model_the_job_fails_with_a_reason(start, tmp_path):
    page = start()
    study = page.upload(phantom_files(tmp_path / "phantom")[0].read_bytes(), scan="CT")
    ended = page.wait(study, "failed", "complete", "refused")
    assert ended["state"] == "failed" and ended["error"]["kind"] == "segmentation_unavailable"
    assert page.ok("POST", f"studies/{study}/again", {})["state"] == "queued"
    assert page.wait(study, "failed")["error"]["kind"] == "segmentation_unavailable"


# -- when something breaks ---------------------------------------------------------------------------------


@pytest.fixture
def slow_blender(tmp_path, monkeypatch):
    """Holds a job at its last stage, so that a test can break it there."""
    tool = tmp_path / "blender"
    tool.write_text("#!/bin/sh\necho $$ > " + str(tmp_path / "blender.pid") + "\nexec sleep 60\n")
    tool.chmod(0o755)
    monkeypatch.setenv("TRASLUZ_BLENDER", str(tool))
    return tmp_path / "blender.pid"


def _alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def test_a_crashed_job_is_marked_and_the_next_one_runs(start, monkeypatch):
    page = start(worker=False)
    first, second = (page.ok("POST", "studies/example")["id"] for _ in range(2))
    assert page.study(second)["waiting_for"] == 1
    worker = page.app.worker
    run = worker._run

    def run_and_kill(key, what, more, look):
        def look_and_kill(_):
            os.killpg(worker._current[1].pid, signal.SIGKILL)

        return run(key, what, more, look_and_kill if key[0] == first else look)

    monkeypatch.setattr(worker, "_run", run_and_kill)
    page.app.start_worker()
    ended = page.wait(first, "failed", "complete")
    assert ended["error"] == {"kind": "crashed", "detail": "SIGKILL"}
    assert page.wait(second, "complete", "failed")["state"] == "complete"


def test_a_restart_keeps_the_queue_and_never_leaves_a_job_running(start, tmp_path):
    page = start(worker=False)
    store = page.app.store
    cut, waiting = (page.ok("POST", "studies/example")["id"] for _ in range(2))
    arriving = page.ok("POST", "studies", STATEMENT)["id"]
    store.update(cut, state="running")  # as a service that lost its power leaves it
    folder = store.folder(arriving)
    stop(page.app)
    page = start()
    assert page.study(cut)["state"] == "failed"
    assert page.study(cut)["error"] == {"kind": "interrupted"}
    assert page.ask("GET", f"studies/{arriving}")[0] == 404 and not folder.exists()
    assert page.wait(waiting, "complete", "failed")["state"] == "complete"
    page.ok("POST", f"studies/{cut}/again", {})
    assert page.wait(cut, "complete", "failed")["state"] == "complete"


def test_stopping_the_service_ends_the_job_with_its_children(start, slow_blender):
    page = start()
    study = page.ok("POST", "studies/example")["id"]
    until(slow_blender.exists, 60)
    shown = until(lambda: (s := page.study(study))["viewer"] and s)  # already there to look at
    assert shown["state"] == "running" and shown["stage"] == "pictures"
    assert shown["result"]["has_3d_model"]
    pid = int(until(slow_blender.read_text))
    stop(page.app)
    until(lambda: not _alive(pid))
    page = start(worker=False)
    ended = page.study(study)
    assert ended["state"] == "complete"
    assert ended["pictures"] == {"state": "failed", "reason": "interrupted"}


def test_cancel_and_delete(start, slow_blender):
    page = start()
    first, second = (page.ok("POST", "studies/example")["id"] for _ in range(2))
    until(slow_blender.exists, 60)
    assert page.ask("DELETE", f"studies/{first}") == (409, {"error": "wrong_state"})
    page.ok("POST", f"studies/{second}/cancel")
    assert page.study(second)["state"] == "cancelled"
    page.ok("POST", f"studies/{first}/cancel")
    assert page.wait(first, "complete")["pictures"]["reason"] == "cancelled"
    folder = page.app.store.folder(first)
    until(lambda: not page.app.worker.busy_with(first))
    page.ok("DELETE", f"studies/{first}")
    assert not folder.exists() and page.ask("GET", f"studies/{first}")[0] == 404


@pytest.mark.parametrize("long", [False, True])
def test_copies_of_the_images_do_not_outlive_a_job(monkeypatch, long):
    """Whatever the job leaves, and at a path short enough for a socket below it."""
    import tempfile

    from trasluz.app import worker as w
    from trasluz.app.store import Store

    leave = "import os; p = os.environ['TRASLUZ_LAB_WORK']; open(p + '/copy', 'w'); print(p)"
    monkeypatch.setattr(w, "_JOB", leave)
    with tempfile.TemporaryDirectory(dir="/tmp") as short:
        store = Store(Path(short) / ("long" * 10 if long else "d") / "studies")
        study = store.create("synthetic").id
        assert w.Worker(store, None)._run((study, 1), "build", [], lambda _: None) == 0
        used = (store.folder(study) / "job" / "log.txt").read_text().strip()
        assert len(used) <= 50 and not Path(used).exists()
        assert used.startswith("/var/tmp/" if long else str(store.root.parent))


def test_the_command_starts_the_service_and_ends_on_sigterm(tmp_path):
    import subprocess
    import sys

    command = [sys.executable, "-m", "trasluz", "app", "--data", str(tmp_path / "d"), "--port", "0"]
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    first, second = process.stdout.readline(), process.stdout.readline()
    assert first.startswith("open http://127.0.0.1:") and "with this code: " in second
    process.send_signal(signal.SIGTERM)
    rest, _ = process.communicate(timeout=20)
    assert process.returncode == 0 and "stopped after" in rest


def test_a_run_is_told_where_the_earlier_runs_of_its_study_are(tmp_path):
    study = tmp_path / "studies" / "a"
    outs = {}
    for run in (study, study / "runs/2", study / "runs/10", study / "runs/.deleted-3-1"):
        outs[run.name] = run / "private/runs/k/out"
        outs[run.name].mkdir(parents=True)
    other = tmp_path / "studies" / "b/private/runs/k/out"
    other.mkdir(parents=True)
    assert earlier_outputs(study / "runs/10") == (outs["2"], outs["a"])
    assert earlier_outputs(study) == (outs["10"], outs["2"])


def test_an_exam_of_the_spine_is_also_shown_from_behind():
    from trasluz.app.job import standard_orders

    def wanted(**what):
        return [(a["look"], a["views"]) for _, a in standard_orders("rp", **what)]

    assert wanted(with_image=True) == [("atlas", ["left"]), ("cutaway", ["left"])]
    assert wanted(with_image=True, spine=True) == [("atlas", ["left", "posterior"]), ("cutaway", ["left"])]
    assert wanted(with_image=False, spine=True) == [("atlas", ["left", "posterior"])]
