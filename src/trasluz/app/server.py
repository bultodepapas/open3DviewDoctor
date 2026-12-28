"""HTTP for the application. Standard library only, one person, this machine by default.

    /                        the page (web/app/)
    /api/...                 JSON; everything but the login needs a session
    /view/<study>/...        the viewer of trasluz.serve on that study
    /view/<study>/2/...      the same on its second run, and 2.1 with version 1 of an agent's

A study can have several runs (store.py). Where an address may name one, as in
``/api/studies/<study>/runs/2/report``, an address without it means the run that is shown.

A request is looked up in ``_ROUTES`` and in the tables of studies and files. Nothing from an
address is ever joined to a folder. Every change needs the session's CSRF token.
"""

from __future__ import annotations

import hmac
import json
import os
import re
import shutil
import tempfile
import threading
import time
from collections.abc import Callable, Iterable
from http import HTTPStatus
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

from trasluz import __version__
from trasluz.core.hashing import sha256_file
from trasluz.core.recipe import Recipe
from trasluz.core.report import NOTICE_EN, NOTICE_ES
from trasluz.core.run_folder import volume_of_the_model
from trasluz.ingest.discover import DEFAULT_LIMITS, Limits
from trasluz.modeler import sandbox
from trasluz.phantoms import chiral_block
from trasluz.segment.settings import SegmentationError, require_usage_stats_off
from trasluz.segment.settings import Settings as SegmentSettings
from trasluz.serve import server as viewer
from trasluz.serve.changes import NAME as CHANGES
from trasluz.tools import ToolError
from trasluz.tools.admin import add_phantom
from trasluz.tools.wording import draft_note

from . import representations, scenes
from .auditor import EXCHANGE_FOLDER, Auditors
from .auth import Auth, LoginSession, PasswordRefused, TooManyTries, cookie
from .blender import find_blender
from .chat import ChatRefused, Chats, load_agent
from .comparing import ComparisonRefused, Comparisons, Pick
from .demo import Demo
from .files import AuditLog, now, private_folder, take
from .history import History
from .inbox import FOLDER as INBOX_FOLDER
from .inbox import Inbox
from .pairs import Pairs
from .patients import Patient, Patients, UnknownPatient
from .recipes import RECOMMENDED, Catalog, describe
from .remarks import Remark, Remarks, UnknownRemark
from .results import STAGES, NoResult, Results
from .settings import MODES, USAGE_PAGE, Settings, SettingsRefused
from .signin import SignIns
from .store import ENDED, Store, Study, UnknownStudy, WrongState
from .uploads import UploadRefused, Uploads
from .worker import Worker

APP_DIR = viewer.WEB_DIR / viewer.APP_FOLDER
#: The viewer is shown in a frame of the application's own page, and of no other.
VIEWER_CSP = viewer.CSP.replace("frame-ancestors 'none'", "frame-ancestors 'self'")
MAX_JSON_BYTES = 64 * 1024
#: Letters in a person's own words: the name of a study, the label of a patient, a note.
LONGEST = {"name": 80, "label": 60, "note": 2000, "text": 4000, "tag": 32}
MAX_TAGS = 8
#: The picture tools that a person may use from the page.
_ORDERS = ("render_look", "render_view", "render_turntable")
#: Those that may have several lines.
_LINES = ("note", "text")
#: One wait for news of a chat; then a comment is sent, so that both sides notice a lost line.
_NEWS_WAIT_S = 15.0

Route = tuple[str, re.Pattern[str], str, bool]


def _route(method: str, path: str, name: str, *, login: bool = True) -> Route:
    path = path.replace("<any run>", r"<study>(?:/runs/(?P<run>\d{1,6}))?")
    path = path.replace("<study>", r"(?P<study_id>[0-9a-f]{16})")
    path = path.replace("<patient>", r"(?P<patient_id>[0-9a-f]{16})")
    path = path.replace("<approval>", r"(?P<approval_id>[0-9a-f]{12})")
    path = path.replace("<remark>", r"(?P<remark_id>[0-9a-f]{12})")
    path = path.replace("<provider>", r"(?P<provider_id>[0-9a-f]{12})")
    return method, re.compile(path), name, login


#: Method, address, method of the handler, and whether a session is needed. ``<any run>`` is a study,
#: and the number of one of its runs if the address has one.
_ROUTES: tuple[Route, ...] = (
    _route("GET", "/api/session", "session_state", login=False),
    _route("POST", "/api/setup", "set_up", login=False),
    _route("POST", "/api/login", "log_in", login=False),
    _route("POST", "/api/logout", "log_out"),
    _route("POST", "/api/password", "change_password"),
    _route("GET", "/api/installation", "installation"),
    _route("PUT", "/api/mode", "choose_mode"),
    _route("GET", "/api/patients", "list_patients"),
    _route("POST", "/api/patients", "add_patient"),
    _route("PUT", "/api/patients/<patient>", "rename_patient"),
    _route("DELETE", "/api/patients/<patient>", "delete_patient"),
    _route("GET", "/api/recipes", "list_recipes"),
    _route("POST", "/api/recipes", "import_recipe"),
    _route("DELETE", "/api/recipes/(?P<recipe_id>[0-9a-f]{64})", "remove_recipe"),
    _route("GET", "/api/settings", "read_settings"),
    _route("PUT", "/api/settings", "change_settings"),
    _route("DELETE", "/api/settings", "forget_settings"),
    _route("POST", "/api/settings/test", "test_settings"),
    _route("PUT", "/api/settings/chatgpt", "sign_in_with_chatgpt"),
    _route("DELETE", "/api/settings/chatgpt", "sign_out_of_chatgpt"),
    _route("GET", "/api/settings/chatgpt/models", "list_plan_models"),
    _route("POST", "/api/settings/chatgpt/start", "start_chatgpt_sign_in"),
    _route("GET", "/api/settings/chatgpt/start", "read_chatgpt_sign_in"),
    _route("POST", "/api/settings/chatgpt/finish", "finish_chatgpt_sign_in"),
    _route("POST", "/api/settings/<provider>/use", "use_provider"),
    _route("DELETE", "/api/settings/<provider>", "forget_provider"),
    _route("GET", "/api/demo", "demo_status"),
    _route("POST", "/api/demo/open", "demo_open"),
    _route("DELETE", "/api/demo", "demo_delete"),
    _route("GET", "/api/studies", "list_studies"),
    _route("POST", "/api/studies", "create_study"),
    _route("POST", "/api/studies/example", "add_example"),
    _route("GET", "/api/studies/<any run>", "read_study"),
    _route(
        "GET",
        rf"/api/studies/<study>/representations/(?P<representation>{representations.KEY})/preview",
        "representation_preview",
    ),
    _route(
        "GET",
        rf"/api/studies/<study>/representations/(?P<representation>{representations.KEY})/blender",
        "representation_blender",
    ),
    _route("PUT", "/api/studies/<study>", "describe_study"),
    _route("DELETE", "/api/studies/<study>", "delete_study"),
    _route("PUT", r"/api/studies/<study>/files/(?P<number>\d{1,6})", "receive_file"),
    _route("POST", "/api/studies/<study>/finish", "finish_upload"),
    _route("POST", "/api/studies/<any run>/cancel", "cancel"),
    _route("POST", "/api/studies/<study>/again", "run_again"),
    _route("GET", "/api/studies/<study>/runs", "list_runs"),
    _route("DELETE", r"/api/studies/<study>/runs/(?P<run>\d{1,6})", "delete_run"),
    _route("GET", "/api/studies/<any run>/making", "read_making"),
    _route("GET", "/api/studies/<study>/history", "read_history"),
    _route("GET", "/api/studies/<any run>/remarks", "read_remarks"),
    _route("POST", "/api/studies/<any run>/remarks", "add_remark"),
    _route("PUT", "/api/studies/<study>/remarks/<remark>", "change_remark"),
    _route("DELETE", "/api/studies/<study>/remarks/<remark>", "delete_remark"),
    _route("GET", "/api/studies/<study>/comparison", "compare"),
    _route("GET", "/api/studies/<any run>/report", "read_report"),
    _route("GET", "/api/studies/<any run>/pictures", "read_pictures"),
    _route("POST", "/api/studies/<any run>/pictures", "order_pictures"),
    _route("GET", "/api/studies/<study>/pairs", "list_pairs"),
    _route("POST", "/api/studies/<study>/pairs", "order_pair"),
    _route("GET", r"/api/studies/<study>/pairs/(?P<number>\d{1,6})\.png", "send_pair"),
    _route(
        "GET",
        r"/api/studies/<any run>/pictures/(?P<job>jb_[0-9a-f]{16})/(?P<name>[a-z_]+\.(png|mp4))",
        "send_picture",
    ),
    _route("POST", "/api/studies/<any run>/scene", "export_scene"),
    _route("GET", r"/api/studies/<any run>/download/(?P<name>[a-z-]+\.[a-z]+)", "download"),
    _route("POST", "/api/studies/<any run>/modelling", "switch_modelling"),
    _route("POST", "/api/studies/<any run>/audit", "audit_again"),
    _route("GET", "/api/studies/<any run>/chat", "read_chat"),
    _route("POST", "/api/studies/<any run>/chat", "write_chat"),
    _route("DELETE", "/api/studies/<any run>/chat", "end_chat"),
    _route("GET", "/api/studies/<any run>/chat/events", "follow_chat"),
    _route("POST", "/api/studies/<any run>/chat/retry", "retry_chat"),
    _route("GET", "/api/studies/<any run>/chat/preview", "preview_chat"),
    _route("POST", "/api/studies/<any run>/chat/consent", "allow_chat"),
    _route("POST", "/api/studies/<any run>/chat/approvals/<approval>", "decide"),
    _route("POST", "/api/studies/<any run>/chat/texts/<approval>", "approve_text"),
)


class Refused(Exception):
    """An answer other than 200: a status and a code for which the page has words."""

    def __init__(self, status: HTTPStatus, code: str, **more: Any):
        self.status, self.code, self.more = status, code, more
        super().__init__(code)


#: What an error of the parts means as an answer.
_CODED: tuple[tuple[type[Exception], HTTPStatus], ...] = (
    (UploadRefused, HTTPStatus.CONFLICT),
    (ChatRefused, HTTPStatus.CONFLICT),
    (SettingsRefused, HTTPStatus.UNPROCESSABLE_ENTITY),
    (ToolError, HTTPStatus.CONFLICT),
    (ComparisonRefused, HTTPStatus.CONFLICT),
)


class AppServer(ThreadingHTTPServer):
    """One data directory. ``url`` is the address to open."""

    daemon_threads = True
    allow_reuse_port = False

    def __init__(
        self,
        address: tuple[str, int],
        data: Path,
        *,
        allowed_hosts: Iterable[str] = (),
        behind_https: bool = False,
        limits: Limits = DEFAULT_LIMITS,
        agent: Any | None = None,
    ):
        self.data = private_folder(data)
        self._lock_file = take(self.data / ".lock")
        try:
            self.auth = Auth(self.data / "password.json")
            self.settings = Settings(self.data / "settings.json")
            self.audit = AuditLog(self.data / "audit.jsonl")
            self.scene_lock = threading.Lock()
            self.recipes = Catalog(self.data / "recipes.json")
            self.demo = Demo(self.data)
            self.store = Store(self.data / "studies")
            self.patients = Patients(self.data / "patients.json")
            self.uploads = Uploads(self.store, limits)
            self.results = Results(self.store)
            self.comparisons = Comparisons(self.store, self.results)
            self.pairs = Pairs(self.store, self.results)
            self.remarks = Remarks(self.store)
            self.history = History(self.store, self.results, self.comparisons, self.remarks)
            self.worker = Worker(self.store, self.audit)
            self.inbox = Inbox(
                self.data / INBOX_FOLDER, self.store, self.uploads, self.audit, self.worker.wake
            )
            self.chats = Chats(
                self.store, self.settings, self.audit, self.data / "standin", self._ordered, agent
            )
            self.auditors = Auditors(
                self.store, self.chats, self.audit, self.data / EXCHANGE_FOLDER
            )
            self.chats.on_hand_in = self.auditors.handed_in
            self.chats.auditing = self.auditors.running
            self.sign_ins = SignIns(agent, self.data, self.keep_account, self.audit)
            self.behind_https = behind_https
            self.proxy_hosts = {h.lower() for h in allowed_hosts}
            self.allowed_hosts = self.proxy_hosts | {"localhost"}
            self.compressed = viewer.Compressed()
            self.phrases = viewer.phrases()
            self.viewer_pages = viewer.static_files(viewer.WEB_DIR)
            self.pages = _pages(self.viewer_pages)
            for study_id, run in self.store.clean_up():
                error = {"state": "failed", "error": "interrupted"}
                self.audit("job_ended", study=study_id, run=run, **error)
            for study in self.store.all():
                self.remarks.forget_deleted(study.id)
                for run in self.store.unlisted_runs(study.id):
                    self.audit("run_folder_unlisted", study=study.id, run=run)
            super().__init__(address, _Handler)
        except BaseException:
            self._lock_file.close()
            raise

    @property
    def url(self) -> str:
        return viewer.address(self)

    def _ordered(self, study_id: str, run: int) -> None:
        self.store.update(study_id, run, orders=True)
        self.worker.wake()

    def keep_account(self, account: Any) -> None:
        """A sign-in with ChatGPT, kept like a key. Raises ValueError if it is none."""
        self.chats.agent.AccountFile(self.settings.account_file).take_in(account)
        self.audit("chatgpt_signed_in")
        self.end_plan_chats()

    def end_plan_chats(self) -> None:
        """The conversations that the ChatGPT account pays for, when that account changes."""
        if (self.settings.provider or {}).get("kind") == "openai_chatgpt_plan":
            self.chats.end_all()
            self.auditors.stop_all()

    def start_worker(self) -> None:
        self.worker.start()
        self.inbox.start()

    def close(self) -> None:
        """Stops the job that is running, then lets go of the address and the data directory."""
        self.sign_ins.stop()
        self.chats.end_all()
        self.auditors.stop_all()
        self.comparisons.close()
        self.inbox.close()
        self.worker.close()
        self.server_close()
        self._lock_file.close()


def _pages(shared: dict[str, Path]) -> dict[str, Path]:
    """The application's own files, and those it shares with the viewer."""
    root = APP_DIR.resolve(strict=True)
    table = {
        k: p for k, p in shared.items() if k.startswith(("/design/", "/js/", "/vendor/three/"))
    }
    for path in root.rglob("*"):
        if path.suffix in (".html", ".js", ".css") and viewer.inside(root, path):
            table[f"/app/{path.relative_to(root).as_posix()}"] = path
    table["/"] = root / "index.html"
    return table


class _Handler(viewer.Answering):
    server: AppServer

    def do_GET(self) -> None:
        self._dispatch("GET", body=True)

    def do_HEAD(self) -> None:
        self._dispatch("GET", body=False)

    def do_POST(self) -> None:
        self._dispatch("POST", body=True)

    def do_PUT(self) -> None:
        self._dispatch("PUT", body=True)

    def do_DELETE(self) -> None:
        self._dispatch("DELETE", body=True)

    # -- the way in ---------------------------------------------------------------------

    def _dispatch(self, method: str, *, body: bool) -> None:
        self.csp = viewer.CSP  # this object answers every request of a connection
        self._unread = self.headers.get("Transfer-Encoding") is not None or (
            method != "GET" and self.headers.get("Content-Length", "0") != "0"
        )
        self._with_body = body
        if not self._host_allowed():
            self.close_connection = True
            return self._error(HTTPStatus.MISDIRECTED_REQUEST, body)
        try:
            parts = urlsplit(self.path)
            path = unquote(parts.path, errors="strict")
        except (UnicodeDecodeError, ValueError):
            self.close_connection = True
            return self._error(HTTPStatus.BAD_REQUEST, body)
        self._query = parse_qs(parts.query, max_num_fields=10)
        try:
            self._answer(method, path)
        except Refused as r:
            self._refuse(r.status, r.code, **r.more)
        except (UnknownStudy, UnknownPatient, UnknownRemark, NoResult):
            self._refuse(HTTPStatus.NOT_FOUND, "not_found")
        except WrongState:
            self._refuse(HTTPStatus.CONFLICT, "wrong_state")
        except (ConnectionError, TimeoutError):
            self.close_connection = True
        except tuple(kind for kind, _ in _CODED) as error:
            status = next(s for kind, s in _CODED if isinstance(error, kind))
            self._refuse(status, error.code)
        except Exception as error:  # noqa: BLE001 - its text may name a file or quote a request
            self.server.audit("server_error", kind=type(error).__name__)
            self.close_connection = True
            self._refuse(HTTPStatus.INTERNAL_SERVER_ERROR, "internal_error")

    def _answer(self, method: str, path: str) -> None:
        if path.startswith("/api/"):
            for wanted, pattern, name, login in _ROUTES:
                match = pattern.fullmatch(path) if wanted == method else None
                if match is None:
                    continue
                session = self.server.auth.session(self.headers.get("Cookie"))
                if method != "GET":
                    self._refuse_forged(session if login else None)
                if login and session is None:
                    raise Refused(HTTPStatus.UNAUTHORIZED, "login_needed")
                self.session = session
                said = {k: v for k, v in match.groupdict().items() if v}
                if "run" in said:
                    said["run"] = int(said["run"])
                return getattr(self, name)(**said)
            raise Refused(HTTPStatus.NOT_FOUND, "not_found")
        if method != "GET":
            raise Refused(HTTPStatus.NOT_FOUND, "not_found")
        view = re.fullmatch(r"/view/([0-9a-f]{16})(?:/(\d{1,6}(?:\.\d{1,6}h?)?))?(/.*)", path)
        if view:
            return self._viewer(*view.groups())
        page = self.server.pages.get(path)
        if page is None:
            return self._error(HTTPStatus.NOT_FOUND, self._with_body)
        return self._static(page, self._with_body)

    def _refuse_forged(self, session: LoginSession | None) -> None:
        """A change must come from a page of this server. The cookie alone does not show that:
        another program on this machine, at another port, counts as the same site."""
        origin = self.headers.get("Origin")
        host = self.headers.get("Host", "").lower()
        ours = [f"http://{host}", f"https://{host}"]
        # A reverse proxy may hand the request on under another name (Tailscale Serve sends
        # "Host: localhost") and say in X-Forwarded-Host which name the browser used. That
        # name counts only when the service was started behind such a proxy, and only if it
        # is one of the names it was told it may be reached by.
        forwarded = self.headers.get("X-Forwarded-Host", "").strip().lower()
        if (
            self.server.behind_https
            and forwarded
            and viewer.host_name(forwarded) in self.server.proxy_hosts
        ):
            ours.append(f"https://{forwarded}")
        if origin is not None and origin.lower() not in ours:
            raise Refused(HTTPStatus.FORBIDDEN, "other_origin")
        if self.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin":
            raise Refused(HTTPStatus.FORBIDDEN, "other_origin")
        # Without a session there is no token yet. This header alone makes a browser ask first
        # before it sends a request to another origin, and the answer here is no.
        sent = self.headers.get("X-CSRF-Token", "")
        if not sent or (
            session is not None and not hmac.compare_digest(sent.encode(), session.csrf.encode())
        ):
            raise Refused(HTTPStatus.FORBIDDEN, "token_missing")

    # -- reading a request and answering it ---------------------------------------------------

    def _length(self) -> int:
        header = self.headers.get("Content-Length", "")
        if self.headers.get("Transfer-Encoding") or not re.fullmatch(r"\d{1,15}", header):
            raise Refused(HTTPStatus.LENGTH_REQUIRED, "length_missing")
        return int(header)

    def _json_body(self) -> dict[str, Any]:
        kind = self.headers.get("Content-Type", "").partition(";")[0].strip()
        length = self._length()
        if kind != "application/json":
            raise Refused(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "malformed")
        if length > MAX_JSON_BYTES:
            raise Refused(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "malformed")
        raw = self.rfile.read(length)
        self._unread = False
        try:
            data = json.loads(raw)
        except (ValueError, RecursionError):
            data = None
        if not isinstance(data, dict):
            raise Refused(HTTPStatus.BAD_REQUEST, "malformed")
        return data

    def _text(self, data: dict[str, Any], name: str, *, among: Iterable[str] = ()) -> str:
        value = data.get(name)
        if not isinstance(value, str) or (among and value not in among):
            raise Refused(HTTPStatus.BAD_REQUEST, "malformed", field=name)
        return value

    def _own_words(self, data: dict[str, Any], name: str) -> str | None:
        """A person's own text, tidied: nothing invisible, no empty ends. None if nothing is left.
        It is stored as written and is text for the page, never HTML."""
        value = data.get(name)
        if value is None:
            return None
        lines = self._text(data, name).splitlines()
        kept = ["".join(c for c in line.replace("\t", " ") if c.isprintable()) for line in lines]
        text = "\n".join(kept).strip() if name in _LINES else " ".join(" ".join(kept).split())
        if len(text) > LONGEST[name]:
            raise Refused(HTTPStatus.UNPROCESSABLE_ENTITY, "text_too_long", most=LONGEST[name])
        return text or None

    def _described(self, data: dict[str, Any]) -> dict[str, Any]:
        """What a request says of a study in the person's words, and whose study it is."""
        said: dict[str, Any] = {
            name: self._own_words(data, name) for name in ("name", "note") if name in data
        }
        if "tags" in data:
            tags = data["tags"]
            if not isinstance(tags, list) or not all(isinstance(t, str) for t in tags):
                raise Refused(HTTPStatus.BAD_REQUEST, "malformed", field="tags")
            if len(tags) > MAX_TAGS:
                raise Refused(HTTPStatus.UNPROCESSABLE_ENTITY, "too_many_tags", most=MAX_TAGS)
            unique = {}
            for raw in tags:
                tag = self._own_words({"tag": raw}, "tag")
                if tag:
                    unique.setdefault(tag.casefold(), tag)
            said["tags"] = list(unique.values())
        if "patient" in data:
            known = data["patient"] is None or self.server.patients.get(self._text(data, "patient"))
            said["patient"] = known.id if isinstance(known, Patient) else None
        return said

    def _send(self, data: Any, *, headers: dict[str, str] | None = None) -> None:
        self._json(HTTPStatus.OK, data, headers)

    def _refuse(self, status: HTTPStatus, code: str, **more: Any) -> None:
        self._json(status, {"error": code, **more})

    def _json(self, status: HTTPStatus, data: Any, headers: dict[str, str] | None = None) -> None:
        if self._unread:  # what is left of the body would be read as the next request
            self.close_connection = True
        raw = json.dumps(data, ensure_ascii=False).encode()
        self._headers(status, ".json", len(raw), store=False)
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        if self._with_body:
            self._write(raw)

    def _attachment(self, name: str) -> None:
        self._download_name = name

    def end_headers(self) -> None:
        name = getattr(self, "_download_name", None)
        if name:
            self.send_header("Content-Disposition", f'attachment; filename="{name}"')
            self._download_name = None
        super().end_headers()

    # -- login ----------------------------------------------------------------------------------

    def session_state(self) -> None:
        self._send(
            {
                "state": (
                    "open"
                    if self.session
                    else "login"
                    if self.server.auth.has_password
                    else "setup"
                ),
                "csrf": self.session.csrf if self.session else None,
                "mode": self.server.settings.mode if self.session else None,
                "notice": {"en": NOTICE_EN, "es": NOTICE_ES},
                "version": __version__,
            }
        )

    def _guess(self, right: Callable[[], bool]) -> None:
        try:
            if not right():
                self.server.audit("login_failed")
                raise Refused(HTTPStatus.FORBIDDEN, "wrong_password")
        except TooManyTries as wait:
            raise Refused(
                HTTPStatus.TOO_MANY_REQUESTS, "too_many_tries", seconds=wait.seconds
            ) from None
        except PasswordRefused:
            raise Refused(HTTPStatus.UNPROCESSABLE_ENTITY, "password_length") from None

    def _open_session(self) -> None:
        token, session = self.server.auth.start()
        self.server.audit("login")
        value = cookie(token, secure=self.server.behind_https)
        self._send({"csrf": session.csrf}, headers={"Set-Cookie": value})

    def set_up(self) -> None:
        data = self._json_body()
        code, password = self._text(data, "code"), self._text(data, "password")
        if self.server.auth.has_password:
            raise Refused(HTTPStatus.CONFLICT, "wrong_state")
        self._guess(lambda: self.server.auth.first_password(code, password))
        self._open_session()

    def log_in(self) -> None:
        password = self._text(self._json_body(), "password")
        self._guess(lambda: self.server.auth.check(password))
        self._open_session()

    def log_out(self) -> None:
        if session := self.server.auth.session(self.headers.get("Cookie")):
            self.server.sign_ins.stop(session.csrf)
        self.server.auth.end(self.headers.get("Cookie"))
        self._send({}, headers={"Set-Cookie": cookie("", secure=self.server.behind_https)})

    def change_password(self) -> None:
        data = self._json_body()
        old, new = self._text(data, "old"), self._text(data, "new")
        self._guess(lambda: self.server.auth.check(old))
        self._guess(lambda: self.server.auth.set_password(new) is None)
        self.server.sign_ins.stop()  # its login session is over
        self.server.audit("password_changed")
        self._open_session()

    # -- who uses this installation, and the patients of a professional -----------------------------

    def choose_mode(self) -> None:
        """A way of working, not a permission. Nothing is changed but this one word, so whoever
        goes back finds everything as it was."""
        mode = self._text(self._json_body(), "mode", among=MODES)
        self.server.settings.set_mode(mode)
        self.server.audit("mode_chosen", mode=mode)
        self._send({"mode": mode})

    def list_patients(self) -> None:
        self._send({"patients": [self._patient(p) for p in self.server.patients.all()]})

    def _patient(self, patient: Patient) -> dict[str, Any]:
        return patient.model_dump() | {"studies": len(self._studies_of(patient.id))}

    def _studies_of(self, patient_id: str) -> list[Study]:
        return [s for s in self.server.store.all() if s.patient == patient_id]

    def _label(self) -> str:
        label = self._own_words(self._json_body(), "label")
        if label is None:
            raise Refused(HTTPStatus.UNPROCESSABLE_ENTITY, "label_missing")
        return label

    def add_patient(self) -> None:
        patient = self.server.patients.add(self._label())
        self.server.audit("patient_added", patient=patient.id)
        self._send(self._patient(patient))

    def rename_patient(self, patient_id: str) -> None:
        patient = self.server.patients.rename(patient_id, self._label())
        self.server.audit("patient_renamed", patient=patient.id)
        self._send(self._patient(patient))

    def delete_patient(self, patient_id: str) -> None:
        """A patient with studies goes only if the request says what becomes of them: ``keep``
        leaves them without a patient, ``delete`` removes them with everything made from them."""
        self.server.patients.get(patient_id)
        fate = (self._query.get("studies") or [None])[0]
        studies = self._studies_of(patient_id)
        if studies and fate not in ("keep", "delete"):
            raise Refused(HTTPStatus.CONFLICT, "patient_has_studies", studies=len(studies))
        if fate == "delete":
            for study in studies:  # all or none: looked at before the first one goes
                self._refuse_busy_study(study.id)
            for study in studies:
                self._delete(study)
        else:
            for study in studies:
                self.server.store.update(study.id, patient=None)
        self.server.patients.delete(patient_id)
        self.server.audit("patient_deleted", patient=patient_id, studies=len(studies), fate=fate)
        self._send({})

    # -- settings ---------------------------------------------------------------------------------

    def installation(self) -> None:
        """What this machine can do, for the settings page. No path is told."""
        limits = self.server.uploads.limits
        self._send(
            {
                "segmentation": _segmentation_ready(),
                "blender": find_blender() is not None,
                "agent": self.server.chats.agent is not None,
                "free_bytes": shutil.disk_usage(self.server.data).free,
                "max_files": limits.max_files,
                "max_bytes": limits.max_total_bytes,
            }
        )

    def _chatgpt(self) -> Any | None:
        """The sign-in with ChatGPT, or None where the agent cannot be used."""
        kept_in = getattr(self.server.chats.agent, "AccountFile", None)
        return kept_in(self.server.settings.account_file) if kept_in else None

    def read_settings(self, **more: Any) -> None:
        models = getattr(self.server.chats.agent, "DEFAULT_MODELS", {})
        settings = self.server.settings
        said = {"provider": settings.public(), "providers": settings.all_public()}
        account = self._chatgpt()
        plan = account.state() | {"usage_page": USAGE_PAGE} if account else None
        if plan:
            plan |= {"known": self.server.sign_ins.known(), "browser_is_here": self._is_here()}
            plan["attempt"] = self.server.sign_ins.state(self.session.csrf)["state"]
        self._send(said | {"models": models, "chatgpt": plan} | more)

    def change_settings(self) -> None:
        data = self._json_body()
        optional = {k: self._text(data, k) for k in ("base_url", "api_key") if data.get(k)}
        kind = self._text(data, "kind")
        if kind == "openai_chatgpt_plan":
            account = self._chatgpt()
            if account is None or not account.state()["signed_in"]:
                raise SettingsRefused("sign_in_missing")
        self.server.settings.change(kind, self._text(data, "model"), **optional)
        self._provider_changed()

    def sign_in_with_chatgpt(self) -> None:
        """Takes the sign-in that a person made on their own computer (``trasluz chatgpt-signin``).
        It comes in the body, is kept like a key and is never in an answer."""
        account, record = self._chatgpt(), self._json_body().get("account")
        if account is None:
            raise SettingsRefused("sign_in_malformed")
        try:
            self.server.keep_account(record)
        except ValueError:
            raise SettingsRefused("sign_in_malformed") from None
        self.server.sign_ins.stop()
        self.read_settings()

    def _is_here(self) -> bool:
        """Whether the browser seems to run on this machine, so that 127.0.0.1 is the same place
        for both. Through an SSH tunnel it seems so and is not; the page allows for that."""
        passed_on = any(self.headers.get(h) for h in ("Forwarded", "X-Forwarded-For"))
        name = viewer.host_name(self.headers.get("Host", ""))
        near = viewer.is_loopback(self.client_address[0]) and viewer.is_loopback(name)
        return near and not passed_on and not self.server.behind_https

    def start_chatgpt_sign_in(self) -> None:
        """Begins a sign-in on the page (signin.py) and says which address the browser opens."""
        new_account, account = self._json_body().get("new_account") is True, self._chatgpt()
        if account is None:
            raise SettingsRefused("sign_in_failed")
        address = self.server.sign_ins.start(
            self.session.csrf, account.host_id(), here=self._is_here(), new_account=new_account
        )
        self._send({"address": address})

    def read_chatgpt_sign_in(self) -> None:
        self._send(self.server.sign_ins.state(self.session.csrf))

    def finish_chatgpt_sign_in(self) -> None:
        """Takes the address that the browser came back to. It holds a code: it comes in the body
        and is never in an answer."""
        self.server.sign_ins.finish(self.session.csrf, self._text(self._json_body(), "address"))
        self.read_settings()

    def sign_out_of_chatgpt(self) -> None:
        """Forgets the tokens here in any case; ``revoked`` says whether OpenAI confirmed it."""
        self.server.sign_ins.stop()
        account = self._chatgpt()
        revoked = account.sign_out() if account else True
        self.server.audit("chatgpt_signed_out", revoked=revoked)
        self.server.end_plan_chats()
        self.read_settings(revoked=revoked)

    def list_plan_models(self) -> None:
        """What the plan offers for this account. Asks OpenAI, with nothing about a study."""
        self._send(self.server.chats.plan_models())

    def forget_settings(self) -> None:
        self.server.sign_ins.stop()
        self.server.settings.forget()
        if account := self._chatgpt():
            account.sign_out()
        self._provider_changed()

    def use_provider(self, provider_id: str) -> None:
        self._json_body()
        self.server.settings.use(provider_id)
        self._provider_changed()

    def forget_provider(self, provider_id: str) -> None:
        self.server.settings.forget(provider_id)
        self._provider_changed()

    def _provider_changed(self) -> None:
        self.server.chats.end_all()
        self.server.auditors.stop_all()
        self.server.audit("settings_changed", provider=self.server.settings.recipient)
        self.read_settings()

    def test_settings(self) -> None:
        answer = self.server.chats.test()
        self.server.audit("provider_tested", ok=answer["ok"])
        self._send(answer)

    # -- studies ------------------------------------------------------------------------------------

    def list_recipes(self) -> None:
        self._send({"recipes": [describe(r, full=True) for r in self.server.recipes.all()]})

    def import_recipe(self) -> None:
        try:
            recipe = Recipe.model_validate(self._json_body())
        except ValueError:
            raise Refused(HTTPStatus.UNPROCESSABLE_ENTITY, "recipe_invalid") from None
        if error := self.server.recipes.add(recipe):
            raise Refused(HTTPStatus.CONFLICT, error)
        self.server.audit("recipe_imported")
        self._send(describe(recipe, full=True))

    def remove_recipe(self, recipe_id: str) -> None:
        if not self.server.recipes.remove(recipe_id):
            raise Refused(HTTPStatus.NOT_FOUND, "recipe_unknown")
        self.server.audit("recipe_removed")
        self._send({"ok": True})

    def _recipe(self, data: dict[str, Any], study_id: str | None = None) -> Recipe:
        if "recipe_id" not in data:
            return RECOMMENDED
        key = self._text(data, "recipe_id")
        for recipe in self.server.recipes.all():
            if recipe.id == key:
                return recipe
        # A previous run may be repeated after its recipe leaves the catalogue.
        if study_id:
            for run in self.server.store.runs(study_id):
                if run.recipe and run.recipe.id == key:
                    return run.recipe
        raise Refused(HTTPStatus.UNPROCESSABLE_ENTITY, "recipe_unknown")

    def _study(self, study: Study) -> dict[str, Any]:
        """A study as the page gets it."""
        results = self.server.results
        fields = ("id", "number", "kind", "scan", "state", "created", "queued", "started")
        said = study.model_dump(include={*fields, "finished", "files", "bytes", "error"})
        said |= study.model_dump(include={"name", "note", "tags", "patient", "about"})
        runs = self.server.store.runs(study.id)
        return said | {
            "run": study.run_number,
            "recipe": describe(study.recipe),
            "shown": self.server.store.shown(study.id),
            "runs": [self._run(r) for r in runs],
            "result": study.result,
            "pictures": study.pictures,
            "stage": results.stage(study),
            "stages": STAGES,
            "waiting_for": self._waiting_for(study),
            "viewer": study.result is not None and results.has_images(study),
            "draft_note": draft_note() if study.result else None,
            "modelling": self._modelling(study),
            "remarks": len(self.server.remarks.of(study.id)),
        }

    def _run(self, run: Study) -> dict[str, Any]:
        """One of the runs of a study, in the few words a list needs."""
        return {
            "run": run.run_number,
            "recipe": describe(run.recipe),
            "state": run.state,
            "queued": run.queued,
            "finished": run.finished,
            "stage": self.server.results.stage(run),
            "has_3d_model": bool((run.result or {}).get("has_3d_model")),
            "remarks": len(self.server.remarks.of(*run.key)),
        }

    def _waiting_for(self, study: Study) -> int | None:
        if study.state != "queued":
            return None
        place = (study.queued, study.number)
        return sum(
            s.state == "running" or (s.state == "queued" and (s.queued, s.number) < place)
            for s in self.server.store.all_runs()
        )

    def _modelling(self, study: Study) -> dict[str, Any]:
        """The switch for the agent's work on the model, and what came of it."""
        possible = self.server.chats.may_model(study)
        return {
            "possible": possible,
            "on": study.modelling,
            # Without the sandbox an agent's own script is refused; the library still works.
            "scripts": sandbox.contained() if possible and study.modelling else None,
            "audit": study.audit,
            "version": self.server.results.agent_version(study),
        }

    def demo_status(self) -> None:
        self._send(self.server.demo.status())

    def demo_open(self) -> None:
        self._json_body()
        try:
            data = self.server.demo.open()
        except OSError:
            raise Refused(HTTPStatus.SERVICE_UNAVAILABLE, "demo_unavailable") from None
        if data is None:
            raise Refused(HTTPStatus.NOT_FOUND, "not_found")
        self._bytes(data, ".json", True, store=False, gzipped=True)

    def demo_delete(self) -> None:
        self.server.demo.delete()
        self._send(self.server.demo.status())

    def list_studies(self) -> None:
        self._send({"studies": [self._study(s) for s in self.server.store.all()]})

    def create_study(self) -> None:
        data = self._json_body()
        kind = self._text(data, "kind", among=("personal", "public", "synthetic"))
        scan = self._text(data, "scan", among=("CT", "MR")) if data.get("scan") else None
        if data.get("allowed") is not True:  # the person's own statement about these images
            raise Refused(HTTPStatus.UNPROCESSABLE_ENTITY, "statement_missing")
        study = self.server.store.create(
            kind, scan, recipe=self._recipe(data), **self._described(data)
        )
        self.server.audit("upload_started", study=study.id, kind=kind)
        self._send(self._study(study))

    def receive_file(self, study_id: str, number: str) -> None:
        length = self._length()
        try:
            self.server.uploads.receive(study_id, int(number), length, self.rfile.read)
        except UploadRefused as refused:
            if refused.code == "cut_short":
                self.close_connection = True
            raise
        self._unread = False
        self._send({})

    def finish_upload(self, study_id: str) -> None:
        files = self._json_body().get("files")
        if not isinstance(files, int) or isinstance(files, bool):
            raise Refused(HTTPStatus.BAD_REQUEST, "malformed", field="files")
        study = self.server.uploads.finish(study_id, files)
        self.server.audit("upload_finished", study=study_id, files=study.files, bytes=study.bytes)
        self.server.worker.wake()
        self._send(self._study(study))

    def add_example(self) -> None:
        """A test object with known shapes, whose labels stand in for a segmentation model. It
        goes through everything else like any study."""
        store = self.server.store
        data = self._json_body() if self._length() else {}
        study = store.create("synthetic", recipe=self._recipe(data), **self._described(data))
        entry = add_phantom(store.folder(study.id), "example", chiral_block())
        store.set_up_workspace(study.id, entry)
        study = store.update(study.id, state="queued", queued=now(), files=1)
        self.server.audit("example_added", study=study.id)
        self.server.worker.wake()
        self._send(self._study(study))

    def _representation(self, study_id: str, key: str, name: str) -> Path:
        store = self.server.store
        folder = store.folder(study_id)
        source = representations.catalog(folder).get("source")
        if source:
            for run in store.runs(study_id):
                if not run.run or run.state != "complete":
                    continue
                try:
                    volume = volume_of_the_model(self.server.results.out(run))
                except OSError:
                    continue
                if volume and sha256_file(volume) == source:
                    file = representations.checked(folder, key, name, source)
                    if file:
                        return file
                    break
        raise Refused(HTTPStatus.NOT_FOUND, "not_found")

    def representation_preview(self, study_id: str, representation: str) -> None:
        path = self._representation(study_id, representation, "preview.json.gz")
        self._bytes(path.read_bytes(), ".json", self._with_body, store=False, gzipped=True)

    def representation_blender(self, study_id: str, representation: str) -> None:
        path = self._representation(study_id, representation, "scene.blend")
        self.server.audit("download", study=study_id, what="scene.blend")
        self._attachment(f"{representation}.blend")
        self._file(path, self._with_body)

    def read_study(self, study_id: str, run: int | None = None) -> None:
        study = self.server.store.get(study_id, run)
        more = {
            "recipe": describe(study.recipe, full=True),
            "scene_available": scenes.command() is not None,
            "representations": representations.options(self.server.store.folder(study_id)),
            "model_versions": {
                item.run_number: self.server.results.model_versions(item)
                for item in self.server.store.runs(study_id)
                if item.state == "complete" and item.run and (item.result or {}).get("has_3d_model")
            },
            "seconds": self.server.results.seconds(study),
            "downloads": self.server.results.downloads(study) if study.result else {},
        }
        self._send(self._study(study) | more)

    def describe_study(self, study_id: str) -> None:
        """The person's own name and note for a study, whose it is, and which of its runs is shown
        (``shown``, null for the newest complete one). Only what the request holds is changed. The
        log says which of them, and not what was written."""
        store = self.server.store
        store.get(study_id)
        data = self._json_body()
        said = self._described(data)
        shown = data.get("shown")
        if shown is not None and (not isinstance(shown, int) or isinstance(shown, bool)):
            raise Refused(HTTPStatus.BAD_REQUEST, "malformed", field="shown")
        if not said and "shown" not in data:
            raise Refused(HTTPStatus.BAD_REQUEST, "malformed")
        if "shown" in data:
            store.show(study_id, shown)
        if said:
            store.update(study_id, **said)
        what = sorted([*said, *(["shown"] if "shown" in data else [])])
        self.server.audit("study_described", study=study_id, what=what)
        self._send(self._study(store.get(study_id)))

    def cancel(self, study_id: str, run: int | None = None) -> None:
        study = self.server.store.get(study_id, run)
        self.server.worker.cancel(*study.key)
        self.server.audit("job_cancelled", study=study_id, run=study.run_number)
        self._send(self._study(self.server.store.get(*study.key)))

    def run_again(self, study_id: str) -> None:
        """A new run from the uploaded files, with every check, beside the ones there are. After a
        stop it looks past that stop, so the person has to say so."""
        data = self._json_body()
        confirmed = data.get("after_stop") is True
        with self.server.store.lock:
            before = self.server.store.runs(study_id)[0].state
            if before in ("stopped", "refused") and not confirmed:
                raise Refused(HTTPStatus.CONFLICT, "stopped_by_a_check")
            if not self.server.uploads.has_room():
                raise UploadRefused("disk_full")
            study = self.server.store.add_run(study_id, recipe=self._recipe(data, study_id))
        self.server.audit("job_again", study=study_id, run=study.run_number, after=before)
        self.server.worker.wake()
        self._send(self._study(study))

    # -- the runs of a study ----------------------------------------------------------------------------

    def list_runs(self, study_id: str) -> None:
        """Each run with how it was made and what it takes on the disk, the newest first."""
        store, results = self.server.store, self.server.results
        found = []
        for study in store.runs(study_id):
            made = results.how_made(study)
            made.pop("record")  # long, and asked for one by one
            more = {"bytes": store.run_bytes(*study.key), "error": study.error}
            found.append(self._run(study) | {"started": study.started} | more | {"making": made})
        self._send({"shown": store.shown(study_id), "runs": found})

    def read_making(self, study_id: str, run: int | None = None) -> None:
        study = self.server.store.get(study_id, run)
        self._send(
            self._run(study)
            | {
                "recipe": describe(study.recipe, full=True),
                "making": self.server.results.how_made(study),
            }
        )

    def delete_run(self, study_id: str, run: int) -> None:
        """With everything made in it. If somebody wrote remarks about it the request has to say
        that they go too: ``?remarks=delete``."""
        store, remarks = self.server.store, self.server.remarks
        study = store.get(study_id, run)
        self._refuse_busy(study)
        with store.lock:
            if len(store.runs(study_id)) == 1:
                raise Refused(HTTPStatus.CONFLICT, "last_run")
            written = len(remarks.of(study_id, run))
            if written and self._query.get("remarks") != ["delete"]:
                raise Refused(HTTPStatus.CONFLICT, "run_has_remarks", remarks=written)
            store.delete_run(study_id, run)
            remarks.forget_deleted(study_id)
        self.server.chats.end(study_id, run)
        self.server.auditors.stop(study_id, run)
        self.server.results.forget(study)
        self.server.comparisons.forget(study_id, run)
        self.server.pairs.forget(study_id, run)
        self.server.audit("run_deleted", study=study_id, run=run)
        self._send(self._study(store.get(study_id)))

    def compare(self, study_id: str) -> None:
        a, b = (Pick.read((self._query.get(name) or [""])[0]) for name in ("a", "b"))
        self._send(self.server.comparisons.get(study_id, a, b))

    def read_history(self, study_id: str) -> None:
        """Every run and every version of agents on one line of time. ``?save=1``: as a file, with
        the whole records. It holds a person's own words, so the log names its kind and no more."""
        if self._query.get("save") != ["1"]:
            return self._send(self.server.history.of(study_id))
        whole = self.server.history.of(study_id, whole=True)
        self.server.audit("download", study=study_id, what="history")
        self._attachment(f"history-exam-{whole['study']['number']}.json")
        return self._bytes(
            json.dumps(whole, ensure_ascii=False, indent=1).encode(),
            ".json",
            self._with_body,
            store=False,
        )

    # -- remarks about a run, or about a version of an agent's (remarks.py) --------------------------

    def read_remarks(self, study_id: str, run: int | None = None) -> None:
        """Without a number: about every run of the study."""
        self.server.store.get(study_id, run)
        found = self.server.remarks.of(study_id, run)
        self._send({"remarks": [r.model_dump() for r in found]})

    def add_remark(self, study_id: str, run: int | None = None) -> None:
        data = self._json_body()
        study = self.server.store.get(study_id, run)
        version = data.get("version")
        if version is not None:
            if not isinstance(version, int) or isinstance(version, bool):
                raise Refused(HTTPStatus.BAD_REQUEST, "malformed", field="version")
            if version not in self.server.results.version_numbers(study):
                raise NoResult
        by = self._text(data, "by", among=("person", "developer")) if "by" in data else "person"
        remark = self.server.remarks.add(
            study_id,
            study.run_number,
            version,
            self._remark_text(data),
            by=by,
            label=self._own_words(data, "label"),
        )
        # The random id, and nothing that was written.
        self._remark_logged("remark_added", study_id, remark)
        self._send(remark.model_dump())

    def _remark_text(self, data: dict[str, Any]) -> str:
        text = self._own_words(data, "text")
        if text is None:
            raise Refused(HTTPStatus.UNPROCESSABLE_ENTITY, "remark_empty")
        return text

    def change_remark(self, study_id: str, remark_id: str) -> None:
        """``text``, ``label`` or both; a label of null removes it."""
        data = self._json_body()
        said: dict[str, str | None] = {}
        if "text" in data:
            said["text"] = self._remark_text(data)
        if "label" in data:
            said["label"] = self._own_words(data, "label")
        if not said:
            raise Refused(HTTPStatus.BAD_REQUEST, "malformed")
        remark = self.server.remarks.change(study_id, remark_id, **said)
        self._remark_logged("remark_changed", study_id, remark)
        self._send(remark.model_dump())

    def delete_remark(self, study_id: str, remark_id: str) -> None:
        remark = self.server.remarks.delete(study_id, remark_id)
        self._remark_logged("remark_deleted", study_id, remark)
        self._send({})

    def _remark_logged(self, event: str, study_id: str, remark: Remark) -> None:
        where = {"run": remark.run, "version": remark.version}
        self.server.audit(event, study=study_id, remark=remark.id, by=remark.by, **where)

    def delete_study(self, study_id: str) -> None:
        self._refuse_busy_study(study_id)
        self._delete(self.server.store.get(study_id))
        self._send({})

    def _refuse_busy_study(self, study_id: str) -> None:
        for run in self.server.store.runs(study_id):
            self._refuse_busy(run)

    def _refuse_busy(self, study: Study) -> None:
        """Unless nothing works on this run."""
        idle = study.state in (*ENDED, "queued", "uploading")
        if not idle or self.server.worker.busy_with(*study.key):
            raise WrongState(study.state)

    def _delete(self, study: Study) -> None:
        study_id = study.id
        self.server.chats.end(study_id)
        self.server.auditors.stop(study_id)
        self.server.uploads.forget(study_id)
        self.server.store.delete(study_id)
        self.server.remarks.forget(study_id)
        self.server.results.forget(study)
        self.server.audit("study_deleted", study=study_id)

    # -- the agent's work on a model (decision 30) ------------------------------------------------------

    def switch_modelling(self, study_id: str, run: int | None = None) -> None:
        """Off for every run until a person switches it on. The conversation ends, because the
        tools it was started with no longer hold. A version that exists stays."""
        on = self._json_body().get("on")
        if not isinstance(on, bool):
            raise Refused(HTTPStatus.BAD_REQUEST, "malformed", field="on")
        study = self.server.store.get(study_id, run)
        if on and not self.server.chats.may_model(study):
            raise WrongState
        self.server.store.update(*study.key, modelling=on)
        self.server.chats.end(*study.key)
        if not on:
            self.server.auditors.stop(*study.key)
        self.server.audit("modelling_switched", study=study_id, run=study.run_number, on=on)
        self._send(self._study(self.server.store.get(*study.key)))

    def audit_again(self, study_id: str, run: int | None = None) -> None:
        """For an audit that did not finish."""
        self._json_body()
        study = self.server.store.get(study_id, run)
        if not study.modelling or self.server.results.agent_version(study) is None:
            raise WrongState(study.state)
        self.server.auditors.start(*study.key)
        self._send(self._study(self.server.store.get(*study.key)))

    # -- results --------------------------------------------------------------------------------------

    def read_report(self, study_id: str, run: int | None = None) -> None:
        study = self.server.store.get(study_id, run)
        wanted = self._query.get("measurements") == ["1"]
        self._send(self.server.results.report(study, measurements=wanted))

    def read_pictures(self, study_id: str, run: int | None = None) -> None:
        study = self.server.store.get(study_id, run)
        answer = {"orders": self.server.results.orders(study), "pictures": study.pictures}
        around = self.server.results.around_the_spine(study)
        self._send(answer | {"can_draw": find_blender() is not None, "around_the_spine": around})

    def order_pictures(self, study_id: str, run: int | None = None) -> None:
        """A person picks a look, a view and what it is about. The order goes through the tool that
        an assistant has, which checks it."""
        data = self._json_body()
        self._can_render()
        tool = self._text(data, "tool", among=_ORDERS)
        study = self.server.store.get(study_id, run)
        arguments = {k: v for k, v in data.items() if k != "tool"}
        order = self.server.results.order(study, tool, arguments)
        self.server._ordered(*study.key)
        self._send(order)

    def _can_render(self) -> None:
        if find_blender() is None:
            raise Refused(HTTPStatus.CONFLICT, "no_blender")

    def list_pairs(self, study_id: str) -> None:
        self.server.store.get(study_id)
        pairs = self.server.pairs.all(study_id)
        self._send({"pairs": pairs, "can_draw": find_blender() is not None})

    def order_pair(self, study_id: str) -> None:
        data = self._json_body()
        self._can_render()
        a, b = (Pick.read(self._text(data, side)) for side in ("a", "b"))
        view = self._text(data, "view") if "view" in data else "left"
        language = self._text(data, "language", among=("en", "es"))
        pair = self.server.pairs.order(study_id, a, b, view, language)
        if pair["state"] == "queued":
            self.server._ordered(study_id, b.run)
        self._send(pair)

    def send_pair(self, study_id: str, number: str) -> None:
        self.server.store.get(study_id)
        path = self.server.pairs.picture(study_id, int(number))
        if self._query.get("save") == ["1"]:
            self.server.audit("download", study=study_id, what="picture")
            self._attachment(f"side-by-side-{int(number)}.png")
        self._file(path, self._with_body)

    def send_picture(self, study_id: str, job: str, name: str, run: int | None = None) -> None:
        path = self.server.results.picture(self.server.store.get(study_id, run), job, name)
        if self._query.get("save") == ["1"]:
            self.server.audit("download", study=study_id, what="picture")
            self._attachment(name)
        self._file(path, self._with_body)

    def export_scene(self, study_id: str, run: int | None = None) -> None:
        data = self._json_body()
        images = data.get("include_images") is True
        store = self.server.store
        study = store.get(study_id, run)
        if study.state not in ENDED:
            raise Refused(HTTPStatus.CONFLICT, "scene_model")
        # A different studio can be used on an existing model without rerunning reconstruction.
        recipe = (
            self._recipe(data, study_id) if "recipe_id" in data else study.recipe or RECOMMENDED
        )
        out, source = None, None
        slice_only = (
            study.state == "failed"
            and (study.error or {}).get("kind") == "segmentation_unavailable"
        )
        if slice_only or (study.state == "complete" and (study.result or {}).get("has_3d_model")):
            out = self.server.results.out(study)
        elif (study.about or {}).get("kinds") == ["XR"] and study.state in ("refused", "failed"):
            workspace = store.workspace(*study.key)
            source = workspace.path(workspace.config.studies[0].source)
        else:
            raise Refused(HTTPStatus.CONFLICT, "scene_model")
        if not self.server.uploads.has_room():
            raise UploadRefused("disk_full")
        with tempfile.TemporaryDirectory(dir=self.server.data, prefix=".scene-") as folder:
            if not self.server.scene_lock.acquire(blocking=False):
                raise Refused(HTTPStatus.CONFLICT, "scene_busy")
            try:
                path = scenes.build(
                    Path(folder),
                    recipe.blender,
                    out=out,
                    source=source,
                    images=images,
                    slice_only=slice_only,
                    limits=self.server.uploads.limits,
                )
            except scenes.SceneError as error:
                raise Refused(HTTPStatus.UNPROCESSABLE_ENTITY, str(error)) from None
            except Exception as error:  # noqa: BLE001 - never quote file names or header content
                self.server.audit("scene_failed", kind=type(error).__name__)
                raise Refused(HTTPStatus.UNPROCESSABLE_ENTITY, "scene_failed") from None
            finally:
                self.server.scene_lock.release()
            store.get(*study.key)  # the run may have been deleted during export
            self.server.audit("download", study=study_id, run=study.run_number, what="scene.blend")
            self._attachment("scene.blend")
            self._file(path, self._with_body)

    def download(self, study_id: str, name: str, run: int | None = None) -> None:
        study = self.server.store.get(study_id, run)
        if name == "pictures.zip":
            with self.server.results.picture_archive(study) as archive:
                size = archive.seek(0, 2)
                archive.seek(0)
                self._attachment(name)
                self._headers(HTTPStatus.OK, ".zip", size, store=False)
                self.end_headers()
                if self._with_body:
                    shutil.copyfileobj(archive, self.wfile, 1 << 18)
        else:
            path = self.server.results.download(study, name)
            self._attachment(name)
            self._file(path, self._with_body)
        self.server.audit("download", study=study_id, what=name)

    def _viewer(self, study_id: str, picked: str | None, path: str) -> None:
        """The viewer as ``trasluz serve`` shows it, on one run of a study of this installation.
        ``picked``: another run than the one that is shown, and maybe a version of an agent's."""
        self.csp = VIEWER_CSP
        if not path.startswith("/study/") and path != "/phrases.json":
            page = self.server.viewer_pages.get(path)
            if page is None:
                return self._error(HTTPStatus.NOT_FOUND, self._with_body)
            return self._static(page, self._with_body)
        if self.server.auth.session(self.headers.get("Cookie")) is None:
            raise Refused(HTTPStatus.UNAUTHORIZED, "login_needed")
        run, version, handed_in = Pick.read(picked) if picked else (None, None, False)
        study = self.server.store.get(study_id, run)
        if path == "/phrases.json":
            words = self.server.results.fitted(study, self.server.phrases)
            return self._bytes(words, ".json", self._with_body, store=False)
        if path == f"/study/{CHANGES}":
            beside = self._query.get("beside")
            other = Pick.read(beside[0]) if beside else None
            here = Pick(study.key[1], version, handed_in)
            key = (self._query.get("key") or [""])[0]
            return self._send(self.server.comparisons.places(study_id, here, other, key))
        files = self.server.results.viewer_files(study, version, handed_in)
        if path == "/study/manifest.json":
            self.server.audit("viewed", study=study_id)
            data = json.dumps(files.manifest()).encode()
            return self._bytes(data, ".json", self._with_body, store=False)
        file = files.open_path(path.removeprefix("/study/"))
        if file is None:
            return self._error(HTTPStatus.NOT_FOUND, self._with_body)
        if path.startswith("/study/explanation-"):
            words = self.server.results.fitted(study, file.read_bytes())
            return self._bytes(words, ".json", self._with_body, store=False)
        return self._file(file, self._with_body)

    # -- the chat ----------------------------------------------------------------------------------------

    def read_chat(self, study_id: str, run: int | None = None) -> None:
        chat = self.server.chats.get(study_id, run)
        state = self.server.chats.state(study_id, run)
        self._send(
            {
                "state": state,
                "text": (
                    self.server.chats.not_for_personal_text
                    if state == "provider_not_for_personal"
                    else None
                ),
                "provider": self.server.settings.public(),
                "providers": self.server.settings.all_public(),
                "open": chat is not None,
                "busy": bool(chat and chat.busy),
                "texts": self.server.chats.waiting_texts(study_id, run),
            }
        )

    def write_chat(self, study_id: str, run: int | None = None) -> None:
        data = self._json_body()
        text = self._text(data, "text").strip()
        if not text:
            raise Refused(HTTPStatus.BAD_REQUEST, "malformed", field="text")
        language = self._text(data, "language", among=("en", "es"))
        audience = self._text(data, "audience", among=("patient", "clinician"))
        self.server.chats.open(study_id, run, language, audience).send(text)
        self.server.audit("chat_turn", study=study_id, provider=self.server.settings.recipient)
        self._send({})

    def _chat(self, study_id: str, run: int | None):
        chat = self.server.chats.get(study_id, run)
        if self.server.chats.state(study_id, run) != "ready" or chat is None:
            raise Refused(HTTPStatus.CONFLICT, "no_chat")
        return chat

    def retry_chat(self, study_id: str, run: int | None = None) -> None:
        self._chat(study_id, run).retry()
        self.server.audit("chat_turn", study=study_id, provider=self.server.settings.recipient)
        self._send({})

    def end_chat(self, study_id: str, run: int | None = None) -> None:
        self.server.chats.end(*self.server.store.get(study_id, run).key)
        self._send({})

    def follow_chat(self, study_id: str, run: int | None = None) -> None:
        """Server-sent events. A browser that lost the line says which event it saw last."""
        chat = self._chat(study_id, run)
        seen = self.headers.get("Last-Event-ID", "")
        n = int(seen) + 1 if re.fullmatch(r"\d{1,9}", seen) else 0
        self.close_connection = True
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", self.csp)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Connection", "close")
        self.end_headers()
        while self._with_body:
            # Read before the events: what was said before it was closed is still sent.
            closed = chat.closed
            events = chat.after(n, _NEWS_WAIT_S)
            lines = [f"id: {e['n']}\ndata: {json.dumps(e, ensure_ascii=False)}\n\n" for e in events]
            if closed and not events:
                return
            # A session that ended, by logging out or with time, hears nothing more.
            if self.server.auth.session(self.headers.get("Cookie")) is None:
                return
            if not self._write("".join(lines or [": waiting\n\n"]).encode()):
                return
            n += len(events)

    def preview_chat(self, study_id: str, run: int | None = None) -> None:
        self._send(self.server.results.preview(self.server.store.get(study_id, run)))

    def allow_chat(self, study_id: str, run: int | None = None) -> None:
        recipient = self._text(self._json_body(), "recipient")
        self.server.chats.allow(study_id, recipient)
        self.server.audit("chat_allowed", study=study_id, provider=recipient)
        self._send({"state": self.server.chats.state(study_id, run)})

    def decide(self, study_id: str, approval_id: str, run: int | None = None) -> None:
        approved = self._json_body().get("approved")
        if not isinstance(approved, bool):
            raise Refused(HTTPStatus.BAD_REQUEST, "malformed", field="approved")
        self._chat(study_id, run).decide(approval_id, approved)
        self.server.audit("order_decided", study=study_id, approved=approved)
        self._send({})

    def approve_text(self, study_id: str, approval_id: str, run: int | None = None) -> None:
        self._json_body()
        self.server.chats.approve_text(study_id, run, approval_id)
        self.server.audit("text_approved", study=study_id)
        self._send({})


def _segmentation_ready() -> bool:
    """Whether a model is set up. That it runs shows only when it does."""
    try:
        settings = SegmentSettings.from_env()
        require_usage_stats_off(settings.totalseg_home)
    except (SegmentationError, OSError):
        return False
    return settings.totalseg_bin.is_file() and settings.seg_python.is_file()


def make_app(
    data: str | Path,
    host: str = "127.0.0.1",
    port: int = 0,
    *,
    agent: Any | None = None,
    **options: Any,
) -> AppServer:
    """The application on one data directory, bound but not yet running. ``agent`` stands in for
    ``trasluz.agent`` in tests."""
    return AppServer((host, port), Path(data).resolve(), agent=agent or load_agent(), **options)


def set_password(data: str | Path, password: str) -> None:
    """From the terminal, for a password that was forgotten. The service must not be running."""
    folder = private_folder(Path(data).resolve())
    with take(folder / ".lock"):
        Auth(folder / "password.json").set_password(password)


def run_app(
    data: str | Path,
    host: str = "127.0.0.1",
    port: int = 8080,
    *,
    allowed_hosts: Iterable[str] = (),
    behind_https: bool = False,
) -> None:
    """Runs until interrupted or asked to end (SIGTERM). Prints the address to open."""
    import signal

    # A setting for development, which would let an agent's script run outside its sandbox.
    os.environ.pop(sandbox.UNSAFE, None)
    server = make_app(data, host, port, allowed_hosts=allowed_hosts, behind_https=behind_https)

    def stop(*_: Any) -> None:
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    print(f"open {server.url}  (Ctrl+C stops it)", flush=True)
    if server.auth.setup_code:
        print(f"first start: choose a password there with this code: {server.auth.setup_code}")
    if not viewer.is_loopback(host) and not behind_https:
        print("warning: other machines can reach this address, and nothing encrypts the way there")
    print(end="", flush=True)
    server.start_worker()
    started = time.monotonic()
    try:
        server.serve_forever()
    finally:
        server.close()
        print(f"stopped after {time.monotonic() - started:.0f} s", flush=True)


__all__ = ["AppServer", "make_app", "run_app", "set_password"]
