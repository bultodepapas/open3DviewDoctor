"""The server gives out the viewer and a fixed list of results, and nothing else."""

from __future__ import annotations

import gzip
import hashlib
import http.client
import json
import socket
from contextlib import contextmanager
from threading import Thread

import pytest

from trasluz.core.hashing import write_sidecar
from trasluz.serve import make_server
from trasluz.serve.server import _range

GLB = bytes(range(256)) * 8


@pytest.fixture
def run_dir(tmp_path):
    """The shape of a run folder, with invented content. The server reads names and hashes."""
    run = tmp_path / "run"
    for folder in ("ingest/volumes", "segment", "mesh"):
        (run / folder).mkdir(parents=True)
    (run / "model.glb").write_bytes(GLB)
    write_sidecar(run / "model.glb")
    hashes = {}
    for name in ("other", "chosen"):
        path = run / "ingest/volumes" / f"{name}.nii.gz"
        path.write_bytes(gzip.compress(name.encode()))
        hashes[name] = write_sidecar(path)
    series = [
        {"sha256": f"source-{name}", "stacks": [
            {"stack_id": name, "volume_file": f"volumes/{name}.nii.gz", "volume_sha256": digest,
             "shape": [4, 5, 6], "voxel_size_mm": [1.0, 1.0, 2.0], "gates": []}]}
        for name, digest in hashes.items()
    ]
    _write(run / "ingest/study.json", {"series": series, "study_gates": []})
    _write(run / "fidelity-report.json", {
        "source": [{"sha256": "source-chosen"}],
        "acquisition": {"shape": [4, 5, 6], "voxel_size_mm": [1.0, 1.0, 2.0]},
    })
    _write(run / "segment/provenance.json", {"input_sha256": hashes["chosen"]})
    _write(run / "segment/structures.json", {"structures": []})
    (run / "explain-audit.jsonl").write_text("private")
    (tmp_path / "secret.txt").write_text("secret")
    return run


def _write(path, data):
    path.write_text(json.dumps(data))


@contextmanager
def running(run_dir, **options):
    server = make_server(run_dir, **options)
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()


def ask(server, path, method="GET", headers=None):
    connection = http.client.HTTPConnection(*server.server_address[:2], timeout=10)
    connection.request(method, path, headers=headers or {})
    answer = connection.getresponse()
    body = answer.read()
    connection.close()
    return answer, body


@pytest.fixture
def server(run_dir):
    with running(run_dir) as s:
        yield s


def test_it_listens_on_this_machine_only_by_default(server):
    assert server.server_address[0] == "127.0.0.1"


def test_the_viewer_and_the_listed_files_are_served(server):
    for path, kind in {
        "/": "text/html", "/js/app.js": "text/javascript", "/css/viewer.css": "text/css",
        "/design/tokens.css": "text/css", "/design/tokens.json": "application/json",
        "/phrases.json": "application/json", "/study/model.glb": "model/gltf-binary",
        "/study/volume.nii.gz": "application/gzip", "/study/report.json": "application/json",
        "/study/structures.json": "application/json", "/study/manifest.json": "application/json",
    }.items():
        answer, body = ask(server, path)
        assert answer.status == 200, path
        assert answer.headers["Content-Type"].startswith(kind), path
        assert len(body) == int(answer.headers["Content-Length"]) > 0


@pytest.mark.parametrize(
    "path",
    [
        "/../secret.txt", "/study/../../secret.txt", "/study/../model.glb",
        "/study/%2e%2e/%2e%2e/secret.txt", "/study/..%2f..%2fsecret.txt",
        "/study/%252e%252e/secret.txt", "/study/..\\..\\secret.txt", "/js/../../pyproject.toml",
        "//etc/passwd", "/etc/passwd", "/study//etc/passwd", "/study/%2fetc%2fpasswd",
        "/study/model.glb%00.json", "/study/", "/study", "/js/", "/js", "/vendor/",
        "/study/explain-audit.jsonl", "/study/fidelity-report.json", "/study/ingest/study.json",
        "/study/segment/provenance.json", "/study/model.glb.sha256", "/study/other.nii.gz",
        "/vendor/VERSIONS.md", "/vendor/three/LICENSE", "/design/build.py",
    ],
)
def test_nothing_else_is_reachable(server, path):
    answer, body = ask(server, path)
    assert answer.status == 404
    assert b"secret" not in body and path.encode() not in body


def test_an_absolute_address_in_the_request_line_is_only_a_path(server, run_dir):
    answer, _ = ask(server, f"http://127.0.0.1{run_dir}/model.glb")
    assert answer.status == 404


def test_a_link_out_of_the_run_folder_is_not_followed(run_dir):
    (run_dir / "explanation-patient.json").symlink_to(run_dir.parent / "secret.txt")
    (run_dir / "explanation-clinician.json").symlink_to(run_dir / "segment/structures.json")
    with running(run_dir) as server:
        assert ask(server, "/study/explanation-patient.json")[0].status == 404
        assert ask(server, "/study/explanation-clinician.json")[0].status == 200
        files = json.loads(ask(server, "/study/manifest.json")[1])["files"]
        assert "explanation-patient.json" not in files


def test_a_file_replaced_by_a_link_while_running_is_not_followed(server, run_dir):
    (run_dir / "segment/structures.json").unlink()
    (run_dir / "segment/structures.json").symlink_to(run_dir.parent / "secret.txt")
    assert ask(server, "/study/structures.json")[0].status == 404


@pytest.mark.parametrize("method", ["POST", "PUT", "DELETE", "PATCH", "OPTIONS", "TRACE"])
def test_only_reading_is_possible(server, method):
    answer, _ = ask(server, "/study/model.glb", method)
    assert answer.status == 501
    assert "default-src 'self'" in answer.headers["Content-Security-Policy"]


def test_head_gives_the_headers_only(server):
    answer, body = ask(server, "/study/model.glb", "HEAD")
    assert (answer.status, answer.headers["Content-Length"], body) == (200, str(len(GLB)), b"")


@pytest.mark.parametrize("path", ["/", "/js/app.js", "/study/model.glb", "/nothing"])
def test_security_headers_are_on_every_answer(server, path):
    headers = ask(server, path)[0].headers
    policy = headers["Content-Security-Policy"]
    assert "default-src 'self'" in policy
    assert "script-src 'self';" in policy, "no inline script, no eval, no WebAssembly"
    assert "connect-src 'self';" in policy
    assert "http" not in policy, "no other origin"
    assert "unsafe" not in policy
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["Referrer-Policy"] == "no-referrer"
    assert headers["Cross-Origin-Resource-Policy"] == "same-origin"


def test_study_files_are_never_kept_by_the_browser(server):
    for name in ("model.glb", "report.json", "volume.nii.gz", "manifest.json"):
        assert ask(server, f"/study/{name}")[0].headers["Cache-Control"] == "no-store"


def test_a_name_that_is_not_ours_is_refused(server):
    """Another site can point its name at 127.0.0.1, but its name is then in the request."""
    port = server.server_address[1]
    for host, status in {
        f"127.0.0.1:{port}": 200, f"localhost:{port}": 200, f"[::1]:{port}": 200,
        "attacker.example": 421, f"attacker.example:{port}": 421, "": 421,
    }.items():
        assert ask(server, "/study/report.json", headers={"Host": host})[0].status == status, host


def test_ranges(server):
    size = len(GLB)
    for header, (start, stop) in {
        "bytes=0-9": (0, 10), "bytes=2000-": (2000, size), "bytes=-5": (size - 5, size),
        f"bytes=10-{size * 9}": (10, size),
    }.items():
        answer, body = ask(server, "/study/model.glb", headers={"Range": header})
        assert answer.status == 206
        assert answer.headers["Content-Range"] == f"bytes {start}-{stop - 1}/{size}"
        assert body == GLB[start:stop]
    answer, body = ask(server, "/study/model.glb", headers={"Range": f"bytes={size}-"})
    assert (answer.status, answer.headers["Content-Range"], body) == (416, f"bytes */{size}", b"")


@pytest.mark.parametrize("header", ["bytes=0-1,4-5", "items=0-1", "bytes=-", "bytes=9-2", "x", None])
def test_a_range_that_is_not_understood_gets_the_whole_file(header):
    assert _range(header, 100) is None


def test_the_volume_is_the_one_the_model_was_built_from(server, run_dir):
    assert gzip.decompress(ask(server, "/study/volume.nii.gz")[1]) == b"chosen"
    # Without the segmentation's record, the source hash of the report decides.
    (run_dir / "segment/provenance.json").unlink()
    with running(run_dir) as again:
        assert gzip.decompress(ask(again, "/study/volume.nii.gz")[1]) == b"chosen"


def test_an_uncertain_volume_is_left_out_rather_than_guessed(run_dir):
    (run_dir / "segment/provenance.json").unlink()
    report = json.loads((run_dir / "fidelity-report.json").read_text())
    report["source"] = [{"sha256": "source-other"}, {"sha256": "source-chosen"}]
    _write(run_dir / "fidelity-report.json", report)
    with running(run_dir) as server:
        assert ask(server, "/study/volume.nii.gz")[0].status == 404


def test_a_file_that_changed_after_it_was_written_is_withheld(run_dir):
    (run_dir / "model.glb").write_bytes(GLB[::-1])
    with running(run_dir) as server:
        manifest = json.loads(ask(server, "/study/manifest.json")[1])
        assert manifest["withheld"] == ["model.glb"]
        assert ask(server, "/study/model.glb")[0].status == 404


def test_the_manifest_holds_no_path_of_this_machine(server, run_dir):
    text = ask(server, "/study/manifest.json")[1].decode()
    assert str(run_dir) not in text and "chosen" not in text


def test_a_refused_run_reports_the_checks_that_failed(run_dir):
    (run_dir / "model.glb").unlink()
    (run_dir / "fidelity-report.json").unlink()
    study = json.loads((run_dir / "ingest/study.json").read_text())
    failed = {"gate": 1, "check": "x", "kind": "hard", "outcome": "fail", "message": "A slice is missing."}
    study["series"][0]["stacks"][0]["gates"] = [failed, {**failed, "outcome": "pass", "message": "ok"}]
    _write(run_dir / "ingest/study.json", study)
    with running(run_dir) as server:
        manifest = json.loads(ask(server, "/study/manifest.json")[1])
    assert manifest["stop_reasons"] == ["A slice is missing."]


def test_viewer_files_are_compressed_when_the_browser_accepts_it(server):
    plain = ask(server, "/js/app.js")[1]
    answer, packed = ask(server, "/js/app.js", headers={"Accept-Encoding": "gzip"})
    assert answer.headers["Content-Encoding"] == "gzip"
    assert gzip.decompress(packed) == plain


def test_a_malformed_request_gets_a_plain_answer(server):
    with socket.create_connection(server.server_address[:2], timeout=10) as s:
        s.sendall(b"GET /study/../../secret.txt HTTP/9.9.9\r\n\r\n")
        answer = s.recv(4096)
    assert b"Bad Request" in answer and b"secret" not in answer


def test_a_folder_that_does_not_exist_is_an_error(tmp_path):
    with pytest.raises(FileNotFoundError):
        make_server(tmp_path / "nothing")


def _levels(run_dir, content=b"glTF-light", recorded=None):
    folder = run_dir / "levels"
    folder.mkdir()
    (folder / "lod2.glb").write_bytes(content)
    digest = hashlib.sha256(recorded or content).hexdigest()
    index = {"levels": [{"name": "lod2", "files": [{"file": "lod2.glb", "sha256": digest}]}]}
    _write(folder / "levels.json", index)


def test_lighter_versions_are_served_when_the_index_names_them(run_dir):
    _levels(run_dir)
    (run_dir / "levels" / "unlisted.glb").write_bytes(b"x")
    with running(run_dir) as server:
        assert ask(server, "/study/levels/lod2.glb")[1] == b"glTF-light"
        assert ask(server, "/study/levels/levels.json")[0].status == 200
        assert ask(server, "/study/levels/unlisted.glb")[0].status == 404


def test_lighter_versions_that_changed_are_withheld_together(run_dir):
    _levels(run_dir, recorded=b"something else")
    with running(run_dir) as server:
        assert "levels" in server.study.withheld
        assert ask(server, "/study/levels/lod2.glb")[0].status == 404
        assert ask(server, "/study/levels/levels.json")[0].status == 404
