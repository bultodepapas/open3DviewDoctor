"""HTTP for the viewer. Standard library only, read-only, bound to this machine by default.

    server = make_server("out/")      # a free port on 127.0.0.1
    print(server.url)
    server.serve_forever()

Every address the server answers is a key of a table built when it starts. A request is
looked up, never joined to a folder, so there is no path to escape from.
"""

from __future__ import annotations

import gzip
import ipaddress
import json
import re
from collections.abc import Iterable
from functools import partial
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from .changes import NAME as CHANGES
from .changes import Changes, ChangesRefused, NoChanges
from .study import StudyFiles, inside, study_files

#: The viewer's folder and the design tokens it is styled with, in a source checkout.
WEB_DIR = Path(__file__).resolve().parents[3] / "web"
DESIGN_DIR = WEB_DIR.parent / "design"
#: Inside the viewer's folder: the pages of trasluz.app.
APP_FOLDER = "app"
DESIGN_FILES = ("tokens.css", "tokens.json", "icons.svg")

TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".glb": "model/gltf-binary",
    ".blend": "application/octet-stream",
    ".gz": "application/gzip",
    ".png": "image/png",
    ".mp4": "video/mp4",
    ".zip": "application/zip",
}
_STATIC = {".html", ".js", ".css", ".json", ".svg"}

#: img-src data: and blob: are for NiiVue, which carries its font as a data: image.
CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; "
    "connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'none'; "
    "frame-ancestors 'none'"
)
_CHUNK = 1 << 18


class Compressed:
    """Viewer files, gzipped once. For phones on a slow link; the data files are not text."""

    def __init__(self) -> None:
        self._kept: dict[tuple[Path, int], bytes] = {}

    def __call__(self, path: Path) -> bytes:
        key = (path, path.stat().st_mtime_ns)
        if key not in self._kept:
            self._kept[key] = gzip.compress(path.read_bytes(), 6)
        return self._kept[key]


class StudyServer(ThreadingHTTPServer):
    """Serves one run folder. ``url`` is the address to open."""

    daemon_threads = True
    # http.server sets this, which on some systems lets a second process share the port.
    allow_reuse_port = False

    def __init__(self, address, study: StudyFiles, web_dir: Path, allowed_hosts: Iterable[str]):
        self.study = study
        self.web = static_files(web_dir)
        self.phrases = phrases()
        self.allowed_hosts = {h.lower() for h in allowed_hosts} | {"localhost"}
        self.compressed = Compressed()
        self.changes = Changes()
        super().__init__(address, _Handler)

    @property
    def url(self) -> str:
        return address(self)

    def server_close(self) -> None:
        self.changes.close()
        super().server_close()


def static_files(web_dir: Path) -> dict[str, Path]:
    """Address to file for the viewer and the design files. The pages of the application, which
    need its own server, are left out."""
    root = web_dir.resolve(strict=True)
    if not (root / "index.html").is_file():
        raise FileNotFoundError(f"{web_dir} does not hold the viewer (no index.html)")
    table = {}
    for path in root.rglob("*"):
        if path.is_relative_to(root / APP_FOLDER):
            continue
        if path.suffix in _STATIC and not path.is_symlink() and inside(root, path):
            table["/" + path.relative_to(root).as_posix()] = path
    table["/"] = root / "index.html"
    for name in DESIGN_FILES:
        path = DESIGN_DIR / name
        if not path.is_file():
            raise FileNotFoundError(f"{path} is missing: run design/build.py")
        table[f"/design/{name}"] = path
    return table


def phrases() -> bytes:
    """The approved wording of the explanation layer, as it is in the package."""
    source = resources.files("trasluz.explain").joinpath("resources", "phrases.json")
    return source.read_bytes()


def address(server: ThreadingHTTPServer) -> str:
    """The address to open in a browser on this machine."""
    host, port = server.server_address[:2]
    host = "127.0.0.1" if host in ("0.0.0.0", "") else host
    return f"http://{host}:{port}/"


def host_name(header: str) -> str:
    """The name in a Host header, without the port."""
    host = header.strip().lower()
    if host.startswith("["):
        return host[1:].partition("]")[0]
    return host.rpartition(":")[0] if host.count(":") == 1 else host


class Answering(BaseHTTPRequestHandler):
    """How every server here answers: the headers, ranges, plain errors and the check of the
    name it was reached by. A subclass says what is served. The server has ``allowed_hosts``."""

    csp = CSP
    protocol_version = "HTTP/1.1"
    server_version = "trasluz"
    sys_version = ""
    timeout = 60

    def log_message(self, format: str, *args) -> None:
        """Silent: what a person looks at is not written to the terminal."""

    def _host_allowed(self) -> bool:
        """Refuse a name that is not ours.

        A web site can point its own name at 127.0.0.1 and have a visitor's browser read
        this server. Such a request carries the site's name; an address cannot be forged so.
        """
        name = host_name(self.headers.get("Host", ""))
        if name in self.server.allowed_hosts:
            return True
        try:
            ipaddress.ip_address(name)
        except ValueError:
            return False
        return True

    def _static(self, path: Path, body: bool) -> None:
        """A file of the pages themselves: no study content, so the browser may keep it."""
        if "gzip" in self.headers.get("Accept-Encoding", ""):
            return self._bytes(self.server.compressed(path), path.suffix, body, gzipped=True)
        return self._bytes(path.read_bytes(), path.suffix, body)

    def _headers(self, status: HTTPStatus, kind: str, length: int, *, store: bool) -> None:
        self.send_response(status)
        self.send_header("Content-Type", TYPES[kind])
        self.send_header("Content-Length", str(length))
        # no-cache keeps a copy but asks each time; no-store keeps nothing on disk.
        self.send_header("Cache-Control", "no-cache" if store else "no-store")
        self.send_header("Content-Security-Policy", self.csp)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")

    def _bytes(
        self, data: bytes, kind: str, body: bool, *, store: bool = True, gzipped: bool = False
    ) -> None:
        self._headers(HTTPStatus.OK, kind, len(data), store=store)
        if gzipped:
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Vary", "Accept-Encoding")
        self.end_headers()
        if body:
            self._write(data)

    def _file(self, path: Path, body: bool) -> None:
        with path.open("rb") as f:
            size = path.stat().st_size
            try:
                span = _range(self.headers.get("Range"), size)
            except ValueError:
                self._headers(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE, path.suffix, 0, store=False)
                self.send_header("Content-Range", f"bytes */{size}")
                self.end_headers()
                return
            start, stop = span or (0, size)
            status = HTTPStatus.PARTIAL_CONTENT if span else HTTPStatus.OK
            self._headers(status, path.suffix, stop - start, store=False)
            self.send_header("Accept-Ranges", "bytes")
            if span:
                self.send_header("Content-Range", f"bytes {start}-{stop - 1}/{size}")
            self.end_headers()
            if not body:
                return
            f.seek(start)
            left = stop - start
            for chunk in iter(partial(f.read, _CHUNK), b""):
                if left <= 0 or not self._write(chunk[:left]):
                    return
                left -= len(chunk)

    def send_error(self, code, message=None, explain=None) -> None:
        """Answers http.server gives by itself: an unknown method, a malformed request."""
        self.close_connection = True
        self._error(HTTPStatus(code), getattr(self, "command", None) != "HEAD")

    def _error(self, status: HTTPStatus, body: bool) -> None:
        """A plain answer. It never repeats the address that was asked for."""
        data = json.dumps({"error": status.phrase}).encode()
        self._headers(status, ".json", len(data), store=False)
        self.end_headers()
        if body:
            self._write(data)

    def _write(self, data: bytes) -> bool:
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):  # the browser went away
            self.close_connection = True
            return False
        return True


class _Handler(Answering):
    server: StudyServer

    def do_GET(self) -> None:
        self._answer(body=True)

    def do_HEAD(self) -> None:
        self._answer(body=False)

    def _answer(self, *, body: bool) -> None:
        if not self._host_allowed():
            return self._error(HTTPStatus.MISDIRECTED_REQUEST, body)
        try:
            parts = urlsplit(self.path)
            path = unquote(parts.path, errors="strict")
            asked = parse_qs(parts.query, max_num_fields=10)
        except (UnicodeDecodeError, ValueError):
            return self._error(HTTPStatus.BAD_REQUEST, body)
        if path == "/study/manifest.json":
            data = json.dumps(self.server.study.manifest()).encode()
            return self._bytes(data, ".json", body, store=False)
        if path == f"/study/{CHANGES}":
            return self._changes(asked.get("key", [""])[0], body)
        if path == "/phrases.json":
            return self._bytes(self.server.phrases, ".json", body)
        if path.startswith("/study/"):
            file = self.server.study.open_path(path.removeprefix("/study/"))
            if file is None:
                return self._error(HTTPStatus.NOT_FOUND, body)
            return self._file(file, body)
        static = self.server.web.get(path)
        if static is None:
            return self._error(HTTPStatus.NOT_FOUND, body)
        return self._static(static, body)

    def _changes(self, key: str, body: bool) -> None:
        try:
            found = self.server.changes.of(self.server.study, key)
        except NoChanges:
            return self._error(HTTPStatus.NOT_FOUND, body)
        except ChangesRefused:
            return self._error(HTTPStatus.CONFLICT, body)
        return self._bytes(json.dumps(found).encode(), ".json", body, store=False)


_RANGE = re.compile(r"bytes=(\d*)-(\d*)")


def _range(header: str | None, size: int) -> tuple[int, int] | None:
    """The bytes a Range header asks for as (start, stop), or None for the whole file.

    Several ranges, or a header that is not understood, get the whole file, as the HTTP
    standard allows. Raises ValueError when nothing in the file matches.
    """
    match = _RANGE.fullmatch(header.strip()) if header else None
    if match is None or match.groups() == ("", ""):
        return None
    first, last = match.groups()
    if not first:
        start, stop = max(0, size - int(last)), size
    else:
        start, stop = int(first), min(size, int(last) + 1) if last else size
        if last and int(last) < int(first):
            return None
    if start >= stop:
        raise ValueError("no such bytes")
    return start, stop


def make_server(
    run_dir: str | Path,
    host: str = "127.0.0.1",
    port: int = 0,
    *,
    web_dir: str | Path | None = None,
    allowed_hosts: Iterable[str] = (),
) -> StudyServer:
    """A server for one run folder, bound but not yet running. Port 0 picks a free one.

    ``allowed_hosts`` adds names it may be reached by; addresses and localhost always work.
    There is no login: binding to anything but this machine shows the study to that network.
    """
    study = study_files(run_dir)
    return StudyServer((host, port), study, Path(web_dir or WEB_DIR), allowed_hosts)


def serve(run_dir: str | Path, host: str = "127.0.0.1", port: int = 8000) -> None:
    """Serve one run folder until interrupted. Prints the address to open."""
    with make_server(run_dir, host, port) as server:
        print(f"viewer: {server.url}  (Ctrl+C stops it)", flush=True)
        for name in server.study.withheld:
            print(f"not served, it does not match its recorded hash: {name}", flush=True)
        if not is_loopback(host):
            print("warning: other machines can open this address, and there is no login", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("stopped")


def is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


__all__ = ["CSP", "StudyServer", "make_server", "serve"]
