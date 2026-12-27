"""The sign-in with ChatGPT in the application: how it arrives, what is told of it, how it ends.
OpenAI is played by ``fake_openai.py`` on this machine."""

import json
import stat

import pytest
from app_helpers import PASSWORD, Page, until
from fake_openai import EMAIL, call, failed, message, response
from test_app_runs import example, window  # noqa: F401 - window is a fixture

from trasluz.agent import chatgpt_signin

PLAN = {"kind": "openai_chatgpt_plan", "model": "gpt-6.3-astra"}


def canaries(page):
    """The files of the data directory that hold a token or a code."""
    files = [p for p in page.app.data.rglob("*") if p.is_file()]
    return [p.name for p in files if b"canary-" in p.read_bytes()]


def signed_in(page, openai):
    page.ok("PUT", "settings/chatgpt", {"account": openai.record()})
    return page.ok("PUT", "settings", PLAN)


def test_the_sign_in_is_kept_like_a_key(start, openai):
    page = start(worker=False)
    assert page.ok("GET", "settings")["chatgpt"]["signed_in"] is False
    assert page.ask("PUT", "settings", PLAN) == (422, {"error": "sign_in_missing"})
    record = openai.record()
    first = page.ok("PUT", "settings/chatgpt", {"account": record})
    said = page.ok("PUT", "settings", PLAN)
    assert first["chatgpt"] == said["chatgpt"]
    account = {"signed_in", "ended", "email", "ends", "usage_page"}
    assert set(said["chatgpt"]) == account | {"known", "browser_is_here", "attempt"}
    assert said["chatgpt"]["email"] == EMAIL and said["chatgpt"]["signed_in"]
    assert said["provider"]["recipient"] == "openai_chatgpt_plan (api.openai.com)"
    assert not said["provider"]["key_set"] and not said["provider"]["only_public_data"]
    assert "canary" not in json.dumps([first, said])
    assert canaries(page) == ["chatgpt-account.json"]
    kept = page.app.settings.account_file
    assert stat.S_IMODE(kept.stat().st_mode) == 0o600
    models = page.ok("GET", "settings/chatgpt/models")
    assert [m["slug"] for m in models["models"]] == ["gpt-6.2-sol", "gpt-6.3-astra"]
    openai.answers = [response(message("OK"))]
    assert page.ok("POST", "settings/test") == {"ok": True, "text": None}
    assert openai.requests[0][1]["store"] is False

    out = page.ok("DELETE", "settings/chatgpt")
    assert out["revoked"] and not out["chatgpt"]["signed_in"] and out["chatgpt"]["email"] is None
    assert openai.refresh == set() and canaries(page) == []
    answer = page.ok("POST", "settings/test")
    assert not answer["ok"] and "Sign in again" in answer["text"]["en"]
    models = page.ok("GET", "settings/chatgpt/models")
    assert models["models"] == [] and "Sign in again" in models["text"]["en"]
    log = (page.app.data / "audit.jsonl").read_text()
    assert "chatgpt_signed_in" in log and "chatgpt_signed_out" in log
    assert EMAIL not in log and "canary" not in log


def test_what_is_no_sign_in_is_refused_without_repeating_it(start, openai):
    page = start(worker=False)
    for account in (None, "x", {}, openai.record(refresh_token="canary-\n"), [openai.record()]):
        answer = page.ask("PUT", "settings/chatgpt", {"account": account})
        assert answer == (422, {"error": "sign_in_malformed"})
    stranger = Page(page.app)
    body = {"account": openai.record()}
    assert stranger.ask("PUT", "settings/chatgpt", body)[0] == 401
    assert page.ask("PUT", "settings/chatgpt", body, {"X-CSRF-Token": "guess"})[0] == 403
    assert page.ask("PUT", "settings/chatgpt", body, {"Origin": "http://evil.example"})[0] == 403
    assert canaries(page) == []


def test_removing_everything_ends_the_sign_in_too(start, openai):
    page = start(worker=False)
    signed_in(page, openai)
    page.ok("DELETE", "settings")
    assert canaries(page) == [] and openai.refresh == set()


def command(page, openai, monkeypatch, folder, *arguments, password=PASSWORD):
    from trasluz.cli import main

    monkeypatch.setattr(chatgpt_signin, "FOLDER", folder)
    monkeypatch.setattr(chatgpt_signin, "getpass", lambda _: password)
    monkeypatch.setattr(chatgpt_signin.sign_in, "__defaults__", (folder,))
    monkeypatch.setitem(
        chatgpt_signin.sign_in.__kwdefaults__, "open_browser", lambda url: openai.browser()(url)
    )
    return main(["chatgpt-signin", *arguments])


def test_the_command_hands_the_sign_in_to_the_application(
    start, openai, monkeypatch, tmp_path, capsys
):
    page = start(worker=False)
    folder = tmp_path / "laptop"
    assert command(page, openai, monkeypatch, folder, "--send-to", page.app.url) == 0
    state = page.ok("GET", "settings")["chatgpt"]
    assert state["signed_in"] and state["email"] == EMAIL
    said = capsys.readouterr()
    assert EMAIL in said.out and "canary" not in said.out + said.err
    assert PASSWORD not in said.out + said.err
    (kept,) = [p for p in folder.rglob("*") if p.is_file()]
    assert "canary" not in kept.read_text()
    # It logged out again: only the session of the page is left.
    assert len(json.loads((page.app.data / "sessions.json").read_text())) == 1

    # No sign-in is begun that would then have nowhere to go.
    begun = len(openai.authorized)
    wrong = ("--send-to", page.app.url)
    assert command(page, openai, monkeypatch, folder, *wrong, password="not this one") == 3
    assert command(page, openai, monkeypatch, folder, "--send-to", "http://10.0.0.1:1") == 3
    assert len(openai.authorized) == begun


def test_the_command_writes_a_file_that_can_be_copied(start, openai, monkeypatch, tmp_path, capsys):
    page = start(worker=False)
    assert command(page, openai, monkeypatch, tmp_path / "laptop") == 0
    written = tmp_path / "laptop" / "chatgpt-account.json"
    assert stat.S_IMODE(written.stat().st_mode) == 0o600
    assert str(written) in capsys.readouterr().out
    page.app.settings.account_file.write_bytes(written.read_bytes())  # over SSH
    assert page.ok("GET", "settings")["chatgpt"]["signed_in"]


@pytest.fixture
def ready(start, openai):
    page = start()
    study = example(page)
    signed_in(page, openai)
    return page, study


def test_a_chat_needs_a_consent_for_this_receiver_and_leaves_no_token(ready, openai):
    page, study = ready
    state = page.ok("GET", f"studies/{study}/chat")
    assert state["state"] == "consent_needed" and openai.requests == []
    question = {"text": "hola", "language": "es", "audience": "patient"}
    assert page.ask("POST", f"studies/{study}/chat", question)[0] == 409
    who = {"recipient": "openai (api.openai.com)"}  # the same company, asked for with a key
    assert page.ask("POST", f"studies/{study}/chat/consent", who)[0] == 409
    page.ok("POST", f"studies/{study}/chat/consent", {"recipient": state["provider"]["recipient"]})

    openai.answers = [response(call("list_studies")), response(message("Hay un estudio."))]
    page.ok("POST", f"studies/{study}/chat", question)
    until(lambda: not page.ok("GET", f"studies/{study}/chat")["busy"])
    assert len(openai.requests) == 2 and all(b["store"] is False for _, b in openai.requests)
    assert EMAIL not in json.dumps([b for _, b in openai.requests])
    assert canaries(page) == ["chatgpt-account.json"]

    page.ok("DELETE", "settings/chatgpt")  # which ends the conversation
    assert not page.ok("GET", f"studies/{study}/chat")["open"]
    assert canaries(page) == []


def test_the_page_from_the_sign_in_to_the_limit(ready, openai, window):  # noqa: F811
    page, study = ready
    page.ok("DELETE", "settings")
    page.ok("PUT", "mode", {"mode": "patient"})
    w = window(page, "#/settings")
    w.locator("#provider-kind").select_option("openai_chatgpt_plan")
    w.get_by_text("Another way: with a command").click()
    w.get_by_text(f"trasluz chatgpt-signin --send-to {page.app.url.rstrip('/')}").wait_for()
    assert w.get_by_role("button", name="Save", exact=True).is_hidden()
    assert w.get_by_label("API key").is_hidden() and w.get_by_label("Model name").is_hidden()
    chosen = {"name": "a.json", "mimeType": "application/json"}
    w.get_by_label("Sign-in file").set_input_files(chosen | {"buffer": b"{}"})
    w.get_by_text("This is not a sign-in that can be used here.").wait_for()
    record = json.dumps(openai.record()).encode()
    w.get_by_label("Sign-in file").set_input_files(chosen | {"buffer": record})

    w.get_by_text("You’re using your ChatGPT plan").wait_for()
    w.get_by_role("button", name="Got it").click()
    w.get_by_text(f"Signed in with ChatGPT as {EMAIL}.").wait_for()
    usage = w.get_by_role("link", name="Manage usage")
    assert usage.get_attribute("href") == "https://chatgpt.com/settings/usage"
    assert usage.get_attribute("rel") == "noopener noreferrer"
    w.locator("#models option[value='gpt-6.3-astra'][label='GPT-6.3 Astra']").wait_for(
        state="attached"
    )
    assert w.get_by_label("Model name").input_value() == "gpt-6.3-astra"
    w.get_by_role("button", name="Save", exact=True).click()
    w.get_by_text("Saved.").wait_for()
    assert page.app.settings.provider["kind"] == "openai_chatgpt_plan"
    assert "canary" not in w.evaluate("JSON.stringify([{...localStorage}, {...sessionStorage}])")
    assert "canary" not in w.content()

    recipient = page.ok("GET", f"studies/{study}/chat")["provider"]["recipient"]
    page.ok("POST", f"studies/{study}/chat/consent", {"recipient": recipient})
    w.goto(f"{page.app.url}#/study/{study}")
    w.get_by_role("button", name="Ask").click()
    w.get_by_text("Using ChatGPT plan.").wait_for()
    openai.answers = [failed("subscription_sharing_usage_limit_exceeded")]
    w.locator("#question").fill("hello")
    w.locator("#send").click()
    w.get_by_text("Usage limit reached.").wait_for()
    assert w.locator(".log").get_by_role("link", name="Manage usage").count() == 1
    w.get_by_role("button", name="Try again").wait_for()

    w.goto(f"{page.app.url}#/settings")
    w.get_by_role("button", name="Sign out").click()
    w.get_by_text("Signed out. The sign-in is deleted here.").wait_for()
    assert w.get_by_text("You’re using your ChatGPT plan").is_hidden()  # said once
    assert w.trouble == []
