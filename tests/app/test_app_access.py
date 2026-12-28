"""Who gets in, and what a request from somewhere else can do."""

import json
import stat

import pytest
from app_helpers import KEY, PASSWORD, Page, stop

from trasluz.app import set_password
from trasluz.app.auth import FREE_TRIES, IDLE_S, Auth, TooManyTries
from trasluz.app.files import Taken
from trasluz.app.server import _ROUTES

OPEN = {"session_state", "set_up", "log_in"}


def test_nothing_but_the_login_answers_without_a_session(start):
    page = start()
    study = page.ok("POST", "studies/example")["id"]
    stranger = Page(page.app)
    for method, pattern, name, login in _ROUTES:
        assert login == (name not in OPEN)
        if not login:
            continue
        path = pattern.pattern.replace("(?P<study_id>[0-9a-f]{16})", study)
        path = path.replace(r"(?:/runs/(?P<run>\d{1,6}))?", "/runs/1")
        path = path.replace(r"(?P<run>\d{1,6})", "1")
        path = path.replace("(?P<representation>[a-z0-9-]{1,48})", "gold-03")
        path = path.replace("(?P<provider_id>[0-9a-f]{12})", "0" * 12)
        path = path.replace("(?P<recipe_id>[0-9a-f]{64})", "0" * 64)
        path = path.replace("(?P<patient_id>[0-9a-f]{16})", "0" * 16)
        path = path.replace("(?P<approval_id>[0-9a-f]{12})", "0" * 12)
        path = path.replace("(?P<remark_id>[0-9a-f]{12})", "0" * 12)
        path = path.replace(r"(?P<number>\d{1,6})", "0").replace(
            r"(?P<job>jb_[0-9a-f]{16})", "jb_" + "0" * 16
        )
        path = path.replace(r"(?P<name>[a-z_]+\.(png|mp4))", "anterior.png")
        path = path.replace(r"(?P<name>[a-z-]+\.[a-z]+)", "model.glb")
        path = path.replace(r"\.", ".")
        assert "(" not in path
        assert stranger.raw(method, path, b"" if method != "GET" else None)[0] == 401, name
    assert stranger.raw("GET", f"/view/{study}/study/manifest.json")[0] == 401
    assert stranger.raw("GET", "/")[0] == 200


def test_the_first_password_needs_the_code_from_the_terminal(start):
    page = start(login=False)
    assert page.ok("GET", "session")["state"] == "setup"
    wrong = {"code": "guess", "password": PASSWORD}
    assert page.ask("POST", "setup", wrong) == (403, {"error": "wrong_password"})
    code = page.app.auth.setup_code
    short = page.ask("POST", "setup", {"code": code, "password": "short"})
    assert short == (422, {"error": "password_length"})
    page.set_up()
    assert page.ask("POST", "setup", {"code": code, "password": PASSWORD})[0] == 409
    stored = page.app.data / "password.json"
    assert PASSWORD not in stored.read_text() and stat.S_IMODE(stored.stat().st_mode) == 0o600


def test_the_cookie_and_the_end_of_a_session(start):
    page = start()
    _, headers, _ = page.raw("POST", "/api/login", {"password": PASSWORD})
    assert {"HttpOnly", "SameSite=Strict", "Path=/"} <= set(headers["Set-Cookie"].split("; "))
    page = Page(page.app)
    page.log_in(PASSWORD)
    old = page.cookie
    page.ok("POST", "logout")
    page.cookie = old
    assert page.ask("GET", "studies")[0] == 401


def test_a_session_survives_a_restart_and_its_file_opens_nothing(start):
    page = start(worker=False)
    stop(page.app)
    kept = page.app.data / "sessions.json"
    token = page.cookie.partition("=")[2]
    assert stat.S_IMODE(kept.stat().st_mode) == 0o600
    assert token not in kept.read_text() and page.csrf not in kept.read_text()
    page.app = start(worker=False, login=False).app
    assert page.ok("GET", "session")["csrf"] == page.csrf  # a page that is still open goes on
    page.ok("POST", "studies/example")
    page.ok("POST", "logout")
    stop(page.app)
    page.app = start(worker=False, login=False).app
    assert page.ask("GET", "studies")[0] == 401


def test_sessions_that_are_over_do_not_come_back(tmp_path):
    now = [1000.0]
    make = lambda: Auth(tmp_path / "password.json", wall=lambda: now[0])
    auth = make()
    auth.set_password(PASSWORD)
    token, _ = auth.start()
    cookie = f"trasluz_session={token}"
    assert make().session(cookie)
    now[0] -= 900  # a clock that was set back says nothing about the age
    assert make().session(cookie) is None
    now[0] += 900 + IDLE_S + 1
    assert make().session(cookie) is None
    token, _ = make().start()
    make().set_password("another password")  # as from the terminal
    assert make().session(f"trasluz_session={token}") is None


def test_a_new_password_ends_every_other_session(start):
    page, other = (p := start()), Page(p.app)
    other.log_in(PASSWORD)
    assert page.ask("POST", "password", {"old": "not this one", "new": "x" * 12})[0] == 403
    page.csrf = page.ok("POST", "password", {"old": PASSWORD, "new": "another password"})["csrf"]
    assert page.ask("GET", "studies")[0] == 200 and other.ask("GET", "studies")[0] == 401
    assert other.ask("POST", "login", {"password": PASSWORD})[0] == 403


def test_guessing_gets_slower_and_sessions_end(tmp_path):
    now = [0.0]
    auth = Auth(tmp_path / "password.json", clock=lambda: now[0], wall=lambda: now[0])
    auth.set_password(PASSWORD)
    for _ in range(FREE_TRIES):
        assert not auth.check("wrong")
    with pytest.raises(TooManyTries):
        auth.check(PASSWORD)
    now[0] += 3
    assert auth.check(PASSWORD)
    token, session = auth.start()
    assert auth.session(f"trasluz_session={token}") is session
    now[0] += IDLE_S + 1
    assert auth.session(f"trasluz_session={token}") is None


@pytest.mark.parametrize(
    "headers",
    [
        {"X-CSRF-Token": None},
        {"X-CSRF-Token": "wrong"},
        {"Origin": "http://elsewhere.example"},
        {"Origin": "http://127.0.0.1:1"},  # another program on this machine
        {"Origin": "null"},
        {"Sec-Fetch-Site": "cross-site"},
        {"Sec-Fetch-Site": "same-site"},
    ],
)
def test_a_change_must_come_from_our_own_page(start, headers):
    page = start(worker=False)
    assert page.ask("POST", "studies/example", {}, headers)[0] == 403
    assert page.ok("GET", "studies")["studies"] == []


def test_a_name_that_is_not_ours_is_refused(start):
    page = start(worker=False, allowed_hosts=["model.home.arpa"])
    for path in ("/", "/api/session"):
        assert page.raw("GET", path, headers={"Host": "attacker.example"})[0] == 421
        assert page.raw("GET", path, headers={"Host": "model.home.arpa"})[0] == 200


def test_pages_load_nothing_from_elsewhere_and_only_we_frame_the_viewer(start):
    page = start(worker=False)
    study = page.ok("POST", "studies/example")["id"]
    _, headers, body = page.raw("GET", "/")
    assert "default-src 'self'" in headers["Content-Security-Policy"]
    assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]
    assert b"http" not in body
    _, headers, _ = page.raw("GET", f"/view/{study}/")
    assert "frame-ancestors 'self'" in headers["Content-Security-Policy"]
    assert page.raw("GET", "/")[1]["Content-Security-Policy"].endswith("'none'")


@pytest.mark.parametrize(
    "path",
    [
        "/../password.json",
        "/%2e%2e/password.json",
        "/app/../../../password.json",
        "/view/0000000000000000/study/../../study.json",
        "/data/settings.json",
        "/api/studies/..%2f..",
        "/js/../app/js/main.js",
    ],
)
def test_no_address_leads_out_of_the_tables(start, path):
    assert start(worker=False).raw("GET", path)[0] == 404


def test_odd_bodies_are_refused(start):
    page = start(worker=False)
    assert page.ask("POST", "studies", {"kind": "somebody", "allowed": True})[0] == 400
    assert page.ask("POST", "studies", {"kind": "personal"})[0] == 422
    assert page.ask("POST", "studies", b"[]", {"Content-Type": "application/json"})[0] == 400
    assert page.ask("POST", "studies", b"{}", {"Content-Type": "text/plain"})[0] == 415
    assert page.ask("POST", "studies", {"kind": "x" * 70_000})[0] == 413
    chunked = {"Transfer-Encoding": "chunked", "Content-Type": "application/json"}
    assert page.ask("POST", "studies", iter([b"{}"]), chunked)[0] == 411


def test_one_service_per_data_directory(start, tmp_path):
    start(worker=False)
    with pytest.raises(Taken):
        start(login=False)
    with pytest.raises(Taken):
        set_password(tmp_path / "data", "another password")


def test_a_forgotten_password_is_replaced_from_the_terminal(start, tmp_path):
    set_password(tmp_path / "data", "chosen at the terminal")
    page = start(worker=False, login=False)
    assert page.app.auth.setup_code is None
    page.log_in("chosen at the terminal")


# -- the key of the provider ---------------------------------------------------------------------


def test_the_key_never_leaves_the_settings_file(start):
    page = start()
    study = page.ok("POST", "studies/example")["id"]
    page.wait(study, "complete")
    answers = [
        page.ask(
            "PUT", "settings", {"kind": "anthropic", "model": "claude-opus-5-6", "api_key": KEY}
        ),
        page.ask("GET", "settings"),
        page.ask("GET", f"studies/{study}/chat"),
        page.ask("PUT", "settings", {"kind": "anthropic", "model": "claude-sonnet-5-6"}),
        page.ask("PUT", "settings", {"kind": "anthropic", "model": "", "api_key": KEY}),
    ]
    assert [status for status, _ in answers] == [200, 200, 200, 200, 422]
    assert KEY not in json.dumps(answers)
    shown = answers[3][1]["provider"]
    assert shown["key_set"] and shown["key_ends"] == KEY[-4:]
    assert page.app.settings.provider["api_key"] == KEY  # kept for the same receiver
    holders = [
        p for p in page.app.data.rglob("*") if p.is_file() and KEY.encode() in p.read_bytes()
    ]
    assert holders == [page.app.data / "settings.json"]
    assert stat.S_IMODE(holders[0].stat().st_mode) == 0o600


def test_a_stored_key_does_not_go_to_a_new_receiver(start):
    page = start(worker=False)
    page.ok("PUT", "settings", {"kind": "anthropic", "model": "m", "api_key": KEY})
    assert page.ask("PUT", "settings", {"kind": "openai", "model": "m"}) == (
        422,
        {"error": "key_missing"},
    )
    elsewhere = {
        "kind": "openai_compatible",
        "model": "m",
        "base_url": "https://attacker.example/v1",
    }
    page.ok("PUT", "settings", elsewhere)
    assert page.app.settings.provider["api_key"] is None
    plain = elsewhere | {"base_url": "http://attacker.example/v1", "api_key": KEY}
    assert page.ask("PUT", "settings", plain) == (422, {"error": "address_not_encrypted"})
    page.ok("DELETE", "settings")
    assert KEY not in (page.app.data / "settings.json").read_text()


def test_everything_in_the_data_directory_is_private(start):
    page = start()
    page.wait(page.ok("POST", "studies/example")["id"], "complete")
    open_to_others = [
        p for p in page.app.data.rglob("*") if not p.is_symlink() and p.stat().st_mode & 0o077
    ]
    assert open_to_others == []


PROXIED = {"Host": "localhost", "X-Forwarded-Host": "model.home.arpa:10443"}


def test_behind_a_proxy_the_name_the_browser_used_counts_as_ours(start):
    """A proxy such as Tailscale Serve sends "Host: localhost" and the real name beside it."""
    page = start(worker=False, allowed_hosts=["model.home.arpa"], behind_https=True)
    ours = {"Origin": "https://model.home.arpa:10443"}
    assert page.ask("POST", "studies/example", {}, PROXIED | ours)[0] == 200


@pytest.mark.parametrize(
    "headers",
    [
        # the browser was on another site, whatever the proxy says the name was
        PROXIED | {"Origin": "https://elsewhere.example"},
        # a name the service was not told about
        {
            "Host": "localhost",
            "X-Forwarded-Host": "elsewhere.example",
            "Origin": "https://elsewhere.example",
        },
        # the proxy ends HTTPS, so a plain page under that name is not ours
        PROXIED | {"Origin": "http://model.home.arpa:10443"},
    ],
)
def test_behind_a_proxy_other_origins_are_still_refused(start, headers):
    page = start(worker=False, allowed_hosts=["model.home.arpa"], behind_https=True)
    assert page.ask("POST", "studies/example", {}, headers)[0] == 403


def test_without_a_proxy_a_forwarded_name_means_nothing(start):
    page = start(worker=False, allowed_hosts=["model.home.arpa"])
    forged = PROXIED | {"Origin": "https://model.home.arpa:10443"}
    assert page.ask("POST", "studies/example", {}, forged)[0] == 403
