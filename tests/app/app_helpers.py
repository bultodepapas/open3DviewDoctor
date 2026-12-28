"""What the tests of the application share: a small browser, a phantom, a model and a renderer."""

import http.client
import io
import json
import re
import sys
import threading
import time
import zipfile
from pathlib import Path

from trasluz.phantoms import chiral_block
from trasluz.tools import StudyEntry

PASSWORD = "correct horse battery"
KEY = "sk-canary-5d21f0c9ab7e4460"


class Page:
    """Does what a browser would: keeps the cookie, sends the token."""

    def __init__(self, app):
        self.app = app
        self.cookie = None
        self.csrf = "none"

    def raw(self, method, path, body=None, headers=None):
        """status, headers, bytes. ``headers`` with the value None are left out."""
        host, port = self.app.server_address
        send = {"X-CSRF-Token": self.csrf, "Cookie": self.cookie} | (headers or {})
        if isinstance(body, dict):
            body = json.dumps(body).encode()
            send = {"Content-Type": "application/json"} | send
        line = http.client.HTTPConnection(host, port, timeout=30)
        try:
            line.request(method, path, body, {k: v for k, v in send.items() if v is not None})
            answer = line.getresponse()
            data = answer.read()
        finally:
            line.close()
        if set_cookie := answer.getheader("Set-Cookie"):
            self.cookie = set_cookie.partition(";")[0]
        return answer.status, dict(answer.getheaders()), data

    def ask(self, method, path, body=None, headers=None):
        status, _, data = self.raw(method, f"/api/{path}", body, headers)
        return status, json.loads(data)

    def ok(self, method, path, body=None):
        status, data = self.ask(method, path, body)
        assert status == 200, data
        return data

    def set_up(self, password=PASSWORD):
        code = self.app.auth.setup_code
        self.csrf = self.ok("POST", "setup", {"code": code, "password": password})["csrf"]

    def log_in(self, password):
        self.csrf = self.ok("POST", "login", {"password": password})["csrf"]

    def upload(self, *files, **options):
        """The same requests as the page: create, one PUT per file, finish."""
        study = self.ok("POST", "studies", {"kind": "synthetic", "allowed": True} | options)["id"]
        for n, data in enumerate(files):
            status, answer = self.ask("PUT", f"studies/{study}/files/{n}", data)
            assert status == 200, answer
        self.ok("POST", f"studies/{study}/finish", {"files": len(files)})
        return study

    def study(self, study_id):
        return self.ok("GET", f"studies/{study_id}")

    def wait(self, study_id, *states, timeout=90):
        return until(lambda: (s := self.study(study_id))["state"] in states and s, timeout)


def stop(app):
    if app.fileno() != -1:
        app.shutdown()
        app.close()


def until(condition, timeout=30):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if found := condition():
            return found
        time.sleep(0.05)
    raise AssertionError("it did not happen in time")


def phantom_files(folder):
    """A phantom as a person would have it: image, labels and table."""
    chiral_block().save(folder)
    return folder / "image.nii.gz", folder / "labels.nii.gz", folder / "structures.json"


def zipped(files):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as z:
        for name, content in files.items():
            z.writestr(name, content)
    return data.getvalue()


def give_labels(app, study_id, labels, table):
    """The label map stands in for the segmentation model."""
    folder = app.store.folder(study_id)
    source = app.store.workspace(study_id).config.studies[0].source
    for path in (labels, table):
        (folder / path.name).write_bytes(path.read_bytes())
    entry = StudyEntry(source=source, data_class="synthetic", labels=labels.name, table=table.name)
    app.store.set_up_workspace(study_id, entry)


_FAKE_BLENDER = '''#!{python}
"""Stands in for Blender: checks how it is called, writes pictures and a record that fits."""
import json, os, sys
from pathlib import Path

args = sys.argv[1:]
assert {{"-b", "--factory-startup", "--disable-autoexec", "--offline-mode"}} <= set(args), args
assert not [k for k in os.environ if k.startswith("TRASLUZ")]
job_file = Path(args[-1])
script = Path(args[args.index("-P") + 1])
job = json.loads(job_file.read_text())
assert script.stem == job["template"] and script.parent.name == "templates"
renders = job_file.parent / "renders"
renders.mkdir()
if job["template"] == "turntable":
    names = [f"frame-{{n:04d}}.png" for n in range(job["frames"])]
    (renders / "turntable.mp4").write_bytes(b"video")
else:
    names = [f"{{v}}.png" for v in job["views"]]
for name in names:
    (renders / name).write_bytes(b"\\x89PNG " + name.encode())
record = {{"template": job["template"], "version": job["version"], "blender": "5.2.6",
          "geometry": {{"unchanged": True}}}}
if job["template"] == "compare":
    record |= {{k: job[k] for k in ("model_sha256", "other_model_sha256")}}
    record |= {{"other_geometry": {{"unchanged": True}}}}
    (renders / "render.json").write_text(json.dumps(record))
    sys.exit()
report = json.loads((job_file.parents[2] / "out" / "fidelity-report.json").read_text())
keys = [s["key"] for s in report["structures"] if s["key"] not in job.get("hide", [])]
if job["version"] == 1:
    record |= {{"views": names, "structures_shown": keys}}
else:
    focus = job.get("focus", [])
    record |= {{k: job[k] for k in ("look",) if k in job}}
    record |= {{"model_sha256": job["model_sha256"], "pictures": [{{"file": n}} for n in names],
               "structures": [{{"key": k, "role": "focus" if k in focus else "context"}}
                              for k in keys]}}
(renders / "render.json").write_text(json.dumps(record))
'''


def fake_blender(folder: Path) -> Path:
    tool = folder / "blender"
    tool.write_text(_FAKE_BLENDER.format(python=sys.executable))
    tool.chmod(0o755)
    return tool


class Model(threading.Thread):
    """Plays the language model through the files of the stand-in provider.

    Each step is a text, or a list of (tool, arguments) in which a text may stand too. An argument value ``"<name>"`` is replaced
    by the last value that a tool returned under that name.
    """

    def __init__(self, folder, *steps):
        super().__init__(daemon=True)
        self.folder, self.steps = folder, list(steps)
        self.requests = []
        self.start()

    def run(self):
        end = time.monotonic() + 60
        answered = set()
        while self.steps and time.monotonic() < end:
            time.sleep(0.02)
            for path in sorted(self.folder.glob("request-????.json")):
                over = path.with_name(path.name.replace("request", "response")).exists()
                if path.name not in answered and not over and self.steps:
                    self._answer(path)
                    answered.add(path.name)

    def _answer(self, path):
        request = json.loads(path.read_text())
        self.requests.append(request)
        step = self.steps.pop(0)
        seen = {}
        _collect(request["request"]["messages"], seen)
        content = []
        for part in [step] if isinstance(step, str) else step:
            if isinstance(part, str):
                content.append({"type": "text", "text": part})
                continue
            name, arguments = part
            given = {
                k: seen[v[1:-1]] if isinstance(v, str) and v[:1] == "<" else v
                for k, v in arguments.items()
            }
            content.append({"type": "tool_use", "name": name, "input": given})
        target = path.with_name(request["answer_in"])
        part = target.with_name(target.name + ".part")
        part.write_text(json.dumps({"request_id": request["request_id"], "content": content}))
        part.rename(target)


def _collect(value, seen):
    if isinstance(value, dict):
        for k, v in value.items():
            if isinstance(v, str):
                seen[k] = v
            _collect(v, seen)
    elif isinstance(value, list):
        for v in value:
            _collect(v, seen)
    elif isinstance(value, str) and value[:1] in "{[":
        try:
            _collect(json.loads(value), seen)
        except ValueError:
            return
    elif isinstance(value, str):  # as the application writes it to the second agent
        seen.update(re.findall(r"The (\w+_id) is (\w+)", value))
