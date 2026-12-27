"""Signing in with ChatGPT on the settings page. OpenAI is played by ``fake_openai.py``; the person
is played by a request, or by Chrome."""

import json
import re
import socket
import stat
import threading
from contextlib import suppress
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from app_helpers import PASSWORD, Page, until
from fake_openai import CLIENT, EMAIL
from test_app_chatgpt_plan import PLAN, canaries
from test_app_pages import words
from test_app_runs import window  # noqa: F401 - a fixture

from trasluz.agent import chatgpt_account, chatgpt_signin
from trasluz.app import signin
from trasluz.app.settings import SettingsRefused

UNHEARD = "http://127.0.0.1:1455/auth/callback"


@pytest.fixture
def remote(start, openai):
    """The application behind a proxy, so the browser is taken to be on another computer."""
    return start(worker=False, behind_https=True)


def begin(page, **more):
    return page.ok("POST", "settings/chatgpt/start", more)["address"]


def finish(page, address):
    return page.ask("POST", "settings/chatgpt/finish", {"address": address})


def state(page):
    return page.ok("GET", "settings/chatgpt/start")


def refused(code):
    return 422, {"error": code}


def test_the_address_of_the_page_that_cannot_be_opened_is_the_sign_in(remote, openai):
    page = remote
    before = page.ok("GET", "settings")["chatgpt"]
    assert before["browser_is_here"] is False and before["attempt"] == "none"
    assert before["known"] is None and state(page)["state"] == "none"
    address = begin(page)
    asked = {k: v for k, (v,) in parse_qs(urlsplit(address).query).items()}
    assert address.startswith(f"{openai.url}/api/accounts/authorize?")
    assert asked["redirect_uri"] == UNHEARD and asked["client_id"] == "dynamic_agent_client"
    assert asked["ext_agent_host_id"] == (page.app.data / "chatgpt-host-id").read_text().strip()
    assert "code_verifier" not in asked and asked["code_challenge_method"] == "S256"
    assert page.ok("GET", "settings")["chatgpt"]["attempt"] == "waiting"

    back = openai.come_back(address)
    status, said = finish(page, f"  {back.removeprefix('http://')}\n")  # as some browsers show it
    assert status == 200 and said["chatgpt"]["signed_in"] and said["chatgpt"]["email"] == EMAIL
    assert "canary" not in json.dumps(said) and state(page) == {"state": "done", "error": None}
    kept = page.app.settings.account_file
    assert stat.S_IMODE(kept.stat().st_mode) == 0o600 and canaries(page) == [kept.name]
    known = page.app.data / signin.MEMORY_FILE
    assert stat.S_IMODE(known.stat().st_mode) == 0o600
    assert json.loads(known.read_text())["client_id"] == CLIENT
    page.ok("PUT", "settings", PLAN)

    exchanged = len(openai.forms)
    assert finish(page, back) == refused("sign_in_over")  # each address works once
    assert len(openai.forms) == exchanged

    # After a sign-out the same registration is used again, as OpenAI's pages ask.
    page.ok("DELETE", "settings/chatgpt")
    assert page.ok("GET", "settings")["chatgpt"]["known"] == EMAIL
    again = parse_qs(urlsplit(begin(page)).query)
    assert again["client_id"] == [CLIENT] and again["login_hint"] == [EMAIL]
    assert again["ext_agent_host_id"] == [asked["ext_agent_host_id"]]
    log = (page.app.data / "audit.jsonl").read_text()
    assert "chatgpt_signed_in" in log
    assert EMAIL not in log and "canary" not in log and asked["state"] not in log


def test_a_wrong_address_is_refused_and_the_attempt_goes_on(remote, openai):
    address = begin(remote)
    back = openai.come_back(address)
    query = urlsplit(back).query
    other = parse_qs(query)["state"][0][::-1]
    for wrong in (
        "",
        "hello",
        "http://127.0.0.1:1455/auth/callback",
        f"http://localhost:1455/auth/callback?{query}",
        f"https://127.0.0.1:1455/auth/callback?{query}",
        f"http://127.0.0.1:1456/auth/callback?{query}",
        f"http://127.0.0.1:1455/callback?{query}",
        f"http://evil.example/auth/callback?{query}",
        re.sub(r"state=[^&]+", f"state={other}", back),
        re.sub(r"&state=[^&]+", "", back),
        re.sub(r"code=[^&]+&", "", back),
        f"{back}&state=twice",
        f"{back}&x={'y' * 10_000}",
        address,
    ):
        assert finish(remote, wrong) == refused("sign_in_address_wrong"), wrong[:60]
    assert openai.forms == [] and state(remote)["state"] == "waiting"
    assert finish(remote, back)[0] == 200


def test_an_attempt_belongs_to_one_login_and_the_newest_counts(remote, openai):
    first = openai.come_back(begin(remote))
    other = Page(remote.app)
    assert other.ask("POST", "settings/chatgpt/start", {})[0] == 401
    assert other.ask("POST", "settings/chatgpt/finish", {"address": first})[0] == 401
    other.log_in(PASSWORD)
    assert state(other)["state"] == "none"
    assert finish(other, first) == refused("sign_in_over")
    assert remote.ask("POST", "settings/chatgpt/start", {}, {"X-CSRF-Token": "guess"})[0] == 403
    assert (
        remote.ask("POST", "settings/chatgpt/finish", {"address": first}, {"X-CSRF-Token": "x"})[0]
        == 403
    )
    second = openai.come_back(begin(remote))
    assert finish(remote, first) == refused("sign_in_address_wrong")
    assert openai.forms == [] and finish(remote, second)[0] == 200


def test_logging_out_ends_the_attempt(remote, openai):
    back = openai.come_back(begin(remote))
    remote.ok("POST", "logout", {})
    remote.log_in(PASSWORD)
    assert finish(remote, back) == refused("sign_in_over") and openai.forms == []


def test_an_attempt_waits_ten_minutes(remote, openai):
    back = openai.come_back(begin(remote))
    late = remote.app.sign_ins._clock() + signin.PATIENCE_S + 1
    remote.app.sign_ins._clock = lambda: late
    assert finish(remote, back) == refused("sign_in_over") and openai.forms == []
    assert state(remote) == {"state": "failed", "error": "sign_in_over"}


def test_the_checks_of_the_command_hold_here_too(remote, openai):
    def attempt(*, decline=False, new_account=False, **callback):
        address = begin(remote, new_account=new_account)
        return finish(remote, openai.come_back(address, decline, **callback))

    assert attempt(decline=True) == refused("sign_in_declined")
    assert state(remote) == {"state": "failed", "error": "sign_in_declined"}
    assert attempt(iss="https://evil.example") == refused("sign_in_not_valid")
    assert openai.authorized[-1]["prompt"] == "consent"  # only after a refusal
    assert attempt(client_id=None) == refused("sign_in_not_valid")
    assert attempt(code=None, error="server_error") == refused("sign_in_failed")
    assert openai.forms == []
    openai.claims = {"nonce": "another"}
    assert attempt() == refused("sign_in_not_valid")
    openai.claims, openai.token_error = {}, (400, {"error": "invalid_grant"})
    assert attempt() == refused("sign_in_code_refused")
    openai.token_error, openai.granted = None, "openid profile email offline_access"
    assert attempt() == refused("sign_in_declined")  # signed in, but without the plan
    assert canaries(remote) == []

    openai.granted = chatgpt_account.SCOPES
    assert attempt()[0] == 200
    remote.ok("DELETE", "settings/chatgpt")
    openai.subject, kept = "user-2", set(openai.refresh)
    assert attempt() == refused("sign_in_other_account")
    assert openai.refresh == kept and canaries(remote) == []  # that session was ended at OpenAI
    assert attempt(client_id="oaiapp_other") == refused("sign_in_other_account")
    status, said = attempt(new_account=True)
    assert status == 200 and said["chatgpt"]["signed_in"]
    assert openai.authorized[-1]["client_id"] == "dynamic_agent_client"
    assert "canary" not in (remote.app.data / "audit.jsonl").read_text()


def test_no_answer_from_openai_ends_the_attempt(remote, openai, monkeypatch):
    back = openai.come_back(begin(remote))
    with socket.create_server(("127.0.0.1", 0)) as s:
        closed = f"http://127.0.0.1:{s.getsockname()[1]}"
    monkeypatch.setattr(chatgpt_account, "ISSUER", closed)
    assert finish(remote, back) == refused("sign_in_no_answer")
    assert state(remote) == {"state": "failed", "error": "sign_in_no_answer"}


def test_signing_out_while_the_code_is_exchanged_keeps_nothing(remote, openai, monkeypatch):
    back = openai.come_back(begin(remote))
    exchange = chatgpt_account.exchange_code

    def slow(*given):
        found = exchange(*given)
        remote.app.sign_ins.stop()
        return found

    monkeypatch.setattr(chatgpt_account, "exchange_code", slow)
    assert finish(remote, back) == refused("sign_in_over")
    assert canaries(remote) == [] and openai.refresh == set()


def test_two_answers_at_once_are_exchanged_once(remote, openai):
    back = openai.come_back(begin(remote))
    ends = []
    owner = remote.app.sign_ins._now.owner

    def go():
        try:
            remote.app.sign_ins.finish(owner, back)
            ends.append("done")
        except SettingsRefused as error:
            ends.append(error.code)

    both = [threading.Thread(target=go) for _ in range(2)]
    for t in both:
        t.start()
    for t in both:
        t.join()
    assert sorted(ends) == ["done", "sign_in_over"]
    assert [f["grant_type"] for _, f in openai.forms] == ["authorization_code"]


def test_on_this_machine_it_finishes_by_itself(start, openai):
    page = start(worker=False)
    assert page.ok("GET", "settings")["chatgpt"]["browser_is_here"] is True
    openai.browser()(begin(page))
    until(lambda: state(page)["state"] == "done")
    assert page.ok("GET", "settings")["chatgpt"]["signed_in"]
    until(lambda: openai.pages)
    assert openai.pages[0][0] == 200 and "go back to the application" in openai.pages[0][1]
    assert canaries(page) == ["chatgpt-account.json"]

    page.ok("DELETE", "settings/chatgpt")
    openai.browser(decline=True)(begin(page))
    until(lambda: state(page) == {"state": "failed", "error": "sign_in_declined"})
    # Through an SSH tunnel it seems to be this machine and is not: then the address helps here too.
    back = openai.come_back(begin(page))
    assert finish(page, back)[0] == 200


def test_a_proxy_shows_that_the_browser_is_elsewhere(start, openai):
    page = start(worker=False)
    for header in ("Forwarded", "X-Forwarded-For"):
        _, said = page.ask("GET", "settings", None, {header: "for=192.0.2.1"})
        assert said["chatgpt"]["browser_is_here"] is False


def test_every_reason_has_words():
    known = words()
    source = Path(signin.__file__).read_text()
    named = set(re.findall(r'"(sign_in_\w+)"', source))
    assert set(signin.CODES.values()) < named
    assert {c for c in named if f"error_{c}" not in known} == set()
    raised = set()
    for part in (chatgpt_account, chatgpt_signin):
        raised |= set(re.findall(r'SignInRefused\("(\w+)"\)', Path(part.__file__).read_text()))
    elsewhere = {"not_a_sign_in", "plan_not_allowed", "no_callback", "address"}
    elsewhere |= {"wrong_password", "not_the_application"}
    assert raised - elsewhere == set(signin.CODES)


# -- the same in Chrome ----------------------------------------------------------------------------


def to_the_plan(w):
    w.get_by_role("button", name="Use your ChatGPT plan").click()
    assert w.locator("#provider-kind").input_value() == "openai_chatgpt_plan"


def signed_in_on(w):
    w.get_by_text("You’re using your ChatGPT plan").wait_for()
    w.get_by_role("button", name="Got it").click()
    w.get_by_text(f"Signed in with ChatGPT as {EMAIL}.").wait_for()
    assert "canary" not in w.content()
    assert "canary" not in w.evaluate("JSON.stringify([{...localStorage}, {...sessionStorage}])")
    w.get_by_role("button", name="Save", exact=True).click()
    w.get_by_text("Saved.").wait_for()


def click(w, name="Sign in with ChatGPT"):
    """The window that opens, once OpenAI has sent it back."""
    with w.context.expect_page() as opened:
        w.get_by_role("button", name=name, exact=True).click()
    return opened.value


def address_bar(opened, wanted):
    """What the window shows as its address once it has come to the page that cannot be opened."""
    playwright = pytest.importorskip("playwright.sync_api")
    for _ in range(200):
        with suppress(playwright.Error):  # Chrome is changing the process behind the window
            chrome = opened.context.new_cdp_session(opened)
            history = chrome.send("Page.getNavigationHistory")
            shown = history["entries"][history["currentIndex"]]["url"]
            if shown.startswith(wanted):
                return shown
        opened.wait_for_timeout(50)
    raise AssertionError("the window never came to that page")


def test_the_whole_way_with_the_browser_on_another_computer(start, openai, window, monkeypatch):  # noqa: F811
    with socket.create_server(("127.0.0.1", 0)) as s:  # and nothing listens there afterwards
        unheard = f"http://127.0.0.1:{s.getsockname()[1]}/auth/callback"
    monkeypatch.setattr(chatgpt_signin, "UNHEARD", unheard)
    page = start(worker=False)
    monkeypatch.setattr("trasluz.app.server._Handler._is_here", lambda _: False)
    page.ok("PUT", "mode", {"mode": "patient"})
    w = window(page, "#/settings")
    to_the_plan(w)
    w.get_by_text("an address that begins with 127.0.0.1. That is expected.").wait_for()

    openai.decline = True
    back = address_bar(click(w), unheard)
    paste = w.get_by_label("Paste the address of that page here")
    paste.fill("127.0.0.1")
    w.get_by_role("button", name="Finish the sign-in").click()
    w.get_by_text("This is not the whole address").wait_for()
    assert paste.input_value() == ""
    paste.fill(back)
    w.get_by_role("button", name="Finish the sign-in").click()
    w.get_by_text("The use of your ChatGPT plan was not allowed").wait_for()

    openai.decline = False
    back = address_bar(click(w), unheard)
    # The page is loaded anew while the attempt waits: it goes on.
    w.reload()
    paste = w.get_by_label("Paste the address of that page here")
    paste.fill(back)
    paste.press("Enter")
    signed_in_on(w)
    assert w.trouble == [] and page.app.settings.provider["kind"] == "openai_chatgpt_plan"


def test_the_whole_way_on_this_machine(start, openai, window):  # noqa: F811
    page = start(worker=False)
    page.ok("PUT", "mode", {"mode": "patient"})
    w = window(page, "#/settings")
    to_the_plan(w)
    opened = click(w)
    opened.get_by_text("You can close this page and go back to the application.").wait_for()
    assert opened.evaluate("window.opener") is None
    signed_in_on(w)  # nobody clicked anything
    w.get_by_role("button", name="Sign out").click()
    w.get_by_text("Signed out. The sign-in is deleted here.").wait_for()
    openai.subject = "user-2"
    click(w)
    w.get_by_text("This is another ChatGPT account than last time").wait_for()
    click(w, "Use another ChatGPT account")
    w.get_by_text(f"Signed in with ChatGPT as {EMAIL}.").wait_for()
    assert w.trouble == []


def test_a_window_that_is_blocked_leaves_a_link(start, openai, window):  # noqa: F811
    page = start(worker=False)
    page.ok("PUT", "mode", {"mode": "patient"})
    w = window(page, "#/settings")
    w.evaluate("window.open = () => null")
    to_the_plan(w)
    w.get_by_role("button", name="Sign in with ChatGPT", exact=True).click()
    with w.context.expect_page():
        w.get_by_role("link", name="Open OpenAI’s page").click()
    w.get_by_text(f"Signed in with ChatGPT as {EMAIL}.").wait_for()
