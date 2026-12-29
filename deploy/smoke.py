"""Exercise the viewer on a local Docker engine with an isolated, disposable library."""

import json
import os
import re
import secrets
import socket
import subprocess
import time
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, ProxyHandler, Request, build_opener

ROOT = Path(__file__).resolve().parents[1]


def main():
    # Explicit project and file: never start, reset or inspect the user's installation.
    project = "trasluz-test-" + secrets.token_hex(8)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = str(sock.getsockname()[1])

    def compose(*args, capture=False, data=None):
        cmd = ["docker", "compose", "--env-file", "/dev/null", "-p", project, "-f", "compose.yaml"]
        return subprocess.run(
            [*cmd, *args],
            cwd=ROOT,
            env=dict(os.environ, TRASLUZ_PORT=port),
            check=True,
            input=data,
            stdout=subprocess.PIPE if capture else None,
        ).stdout

    origin = "http://127.0.0.1:" + port
    cookies = CookieJar()
    http = build_opener(ProxyHandler({}), HTTPCookieProcessor(cookies))
    csrf = "setup"

    def request(path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        headers = {"Content-Type": "application/json", "X-CSRF-Token": csrf, "Origin": origin}
        with http.open(Request(origin + path, data, headers), timeout=15) as response:
            return response.read()

    def api(path, body=None):
        return json.loads(request("/api/" + path, body))

    def verify_saved():
        cookies.clear()
        assert api("session")["state"] == "login"
        api("login", {"password": password})
        assert api("studies/" + study)["state"] == "complete"
        assert request(f"/api/studies/{study}/download/model.glb") == model

    for edition, backend in (("cpu", "cpu"), ("gpu", "cu132")):
        config = compose("-f", f"deploy/{edition}.yaml", "config", "--format", "json", capture=True)
        service = json.loads(config)["services"]["app"]
        assert service["build"]["args"] == {"EDITION": "full", "TORCH_BACKEND": backend}
        assert service["ports"][0]["host_ip"] == "127.0.0.1"
        assert service["volumes"][0]["source"] == "library"
        assert ("deploy" in service) == (edition == "gpu")

    try:
        compose("up", "-d", "--build", "--wait", "--wait-timeout", "120")
        assert compose("port", "app", "8080", capture=True).decode().strip() == origin[7:]
        compose(
            "exec",
            "-T",
            "app",
            "sh",
            "-ec",
            'test "$(id -u)" = 10001 && test ! -w /opt/trasluz && test ! -e /opt/trasluz/.env',
        )
        assert b"open3DviewDoctor" in request("/")
        assert request("/app/js/main.js")
        assert api("session")["state"] == "setup"
        try:
            api("studies")
        except HTTPError as exc:
            assert exc.code == 401
        else:
            raise AssertionError("The library was accessible without a session")
        logs = compose("logs", "--no-color", "app", capture=True)
        code = re.findall(rb"with this code: (\S+)", logs)[-1].decode()
        password = secrets.token_urlsafe(32)
        csrf = api("setup", {"code": code, "password": password})["csrf"]
        assert not api("installation")["segmentation"]
        study = api("studies/example", {})["id"]
        for _ in range(180):
            result = api("studies/" + study)
            if result["state"] not in ("queued", "running"):
                break
            time.sleep(1)
        assert result["state"] == "complete", result["state"]
        model = request(f"/api/studies/{study}/download/model.glb")
        assert model[:4] == b"glTF"
        assert api(f"studies/{study}/report")
        compose("up", "-d", "--force-recreate", "--wait")
        verify_saved()

        # Test a cold restore into a fresh volume in this random project.
        compose("stop")
        tar = (
            "run",
            "--rm",
            "--no-deps",
            "-T",
            "--entrypoint",
            "tar",
            "app",
            "-C",
            "/var/lib/trasluz",
        )
        backup = compose(*tar, "-czf", "-", "library", capture=True)
        assert backup.startswith(b"\x1f\x8b")
        compose("down", "--volumes")
        compose(*tar, "-xzf", "-", data=backup)
        compose("up", "-d", "--wait")
        verify_saved()
        print("OK: private login, synthetic GLB, report, recreation and restore.")
    finally:
        compose("down", "--volumes", "--rmi", "local")


if __name__ == "__main__":
    main()
