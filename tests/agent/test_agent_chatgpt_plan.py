"""A ChatGPT plan in place of a key: the sign-in, its renewal, and the Responses API. Everything
against ``fake_openai.py`` on this machine; no request goes to OpenAI."""

import json
import re
import stat
import threading
import time
from urllib.parse import parse_qs, urlsplit

import pytest
from agent_helpers import OPEN, kinds, only, run, workspace
from fake_openai import CLIENT, EMAIL, REASONING, call, failed, jwt, message, response

from trasluz.agent import REASONS, AccountFile, ChatSession, ProviderConfig, plan_models
from trasluz.agent import test_provider as ask_provider
from trasluz.agent.chatgpt_account import NEW_CLIENT, SCOPES, SignInRefused, identity
from trasluz.agent.chatgpt_signin import APP_NAME, _checked_address, sign_in
from trasluz.agent.messages import ProviderError, Request, UserTurn
from trasluz.agent.providers import _http, make_provider
from trasluz.agent.providers.responses import _BY_CODE
from trasluz.tools import Registry

KIND = "openai_chatgpt_plan"


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    waits = []
    monkeypatch.setattr(_http.post_for_events, "__defaults__", (waits.append,))
    monkeypatch.setattr("trasluz.agent.chatgpt_account.time.sleep", lambda _: None)
    return waits


@pytest.fixture
def signed_in(openai, tmp_path):
    kept = AccountFile(tmp_path / "chatgpt-account.json")
    kept.take_in(openai.record())
    return kept


def config(kept, model="gpt-6.3-astra", **more):
    return ProviderConfig(KIND, model, account_file=kept.path, **more)


def go(openai, folder, *, new_account=False, **browser):
    return sign_in(
        folder,
        new_account=new_account,
        open_browser=openai.browser(**browser),
        say=lambda _: None,
        patience_s=5,
    )


# -- signing in ------------------------------------------------------------------------------------


def test_the_first_sign_in_registers_and_the_next_one_uses_the_registration(openai, tmp_path):
    found = go(openai, tmp_path)
    assert (found.email, found.client_id, found.subject) == (EMAIL, CLIENT, "user-1")
    assert found.signed_in and found.may_use_plan and found.issuer == openai.url

    (first,) = openai.authorized
    assert set(first) == {
        *("client_id", "agent_name_hint", "ext_agent_host_id", "response_type", "redirect_uri"),
        *("scope", "resource", "state", "nonce", "code_challenge_method", "code_challenge"),
    }
    assert first["client_id"] == NEW_CLIENT and first["agent_name_hint"] == APP_NAME
    assert first["scope"] == SCOPES and first["resource"] == "https://api.openai.com/v1"
    assert re.fullmatch(r"http://127\.0\.0\.1:\d+/auth/callback", first["redirect_uri"])
    assert first["code_challenge_method"] == "S256" and "=" not in first["code_challenge"]

    go(openai, tmp_path)
    second = openai.authorized[1]
    assert second["client_id"] == CLIENT and second["login_hint"] == EMAIL
    assert "agent_name_hint" not in second and "prompt" not in second
    assert second["ext_agent_host_id"] == first["ext_agent_host_id"]
    for name in ("state", "nonce", "code_challenge"):  # new for every attempt
        assert first[name] != second[name]

    # What stays on the person's computer could not be used by anybody.
    (kept,) = [p for p in tmp_path.rglob("*") if p.is_file()]
    assert set(json.loads(kept.read_text())) == {"host_id", "client_id", "subject", "email"}
    assert "canary" not in kept.read_text() and stat.S_IMODE(kept.stat().st_mode) == 0o600


def test_an_answer_with_another_state_is_not_taken(openai, tmp_path):
    foreign = ("code=attack&state=wrong&client_id=oaiapp_x", "code=attack", "error=access_denied")
    assert go(openai, tmp_path, before=foreign).email == EMAIL
    assert [status for status, _ in openai.pages] == [400, 400, 400, 200]
    assert [f["grant_type"] for _, f in openai.forms] == ["authorization_code"]  # the real one only
    with pytest.raises(SignInRefused) as refused:
        sign_in(
            tmp_path,
            open_browser=openai.browser(state="wrong"),
            say=lambda _: None,
            patience_s=1.5,
        )
    assert refused.value.code == "no_callback" and len(openai.forms) == 1


def test_the_code_is_worth_nothing_without_the_verifier(openai, tmp_path):
    """The fake checks the proof as the server does; a code of another attempt is refused."""

    def visit(url):
        openai.browser()(url.replace("code_challenge=", "code_challenge=x"))

    with pytest.raises(SignInRefused) as refused:
        sign_in(tmp_path, open_browser=visit, say=lambda _: None, patience_s=5)
    assert refused.value.code == "code_not_accepted"


def test_a_refused_plan_leaves_no_sign_in_and_is_asked_for_again(openai, tmp_path):
    openai.granted = "openid profile email offline_access"
    with pytest.raises(SignInRefused) as refused:
        go(openai, tmp_path)
    assert refused.value.code == "declined" and openai.refresh == set()  # ended at once
    openai.granted = SCOPES
    assert go(openai, tmp_path).may_use_plan
    again = openai.authorized[1]
    assert (again["client_id"], again["prompt"], again["scope"]) == (CLIENT, "consent", SCOPES)
    go(openai, tmp_path)
    assert "prompt" not in openai.authorized[2]

    with pytest.raises(SignInRefused) as refused:
        go(openai, tmp_path, decline=True)
    assert refused.value.code == "declined"


@pytest.mark.parametrize(
    ("callback", "code"),
    [
        ({"client_id": None}, "callback_not_valid"),
        ({"client_id": NEW_CLIENT}, "callback_not_valid"),
        ({"code": None}, "callback_not_valid"),
        ({"iss": "https://attacker.example"}, "callback_not_valid"),
        ({"error": "server_error"}, "failed"),
    ],
)
def test_callbacks_that_are_no_registration(openai, tmp_path, callback, code):
    with pytest.raises(SignInRefused) as refused:
        go(openai, tmp_path, **callback)
    assert refused.value.code == code and openai.forms == []


def test_another_client_or_account_does_not_replace_the_first(openai, tmp_path):
    go(openai, tmp_path)
    with pytest.raises(SignInRefused) as refused:
        go(openai, tmp_path, client_id="oaiapp_other")
    assert refused.value.code == "other_client"
    openai.subject = "user-2"
    with pytest.raises(SignInRefused) as refused:
        go(openai, tmp_path)
    assert refused.value.code == "other_account"
    assert go(openai, tmp_path, new_account=True).subject == "user-2"
    assert openai.authorized[-1]["client_id"] == NEW_CLIENT


@pytest.mark.parametrize(
    ("claims", "signer"),
    [
        ({}, "somebody else"),
        ({"iss": "https://attacker.example"}, "signer"),
        ({"aud": "oaiapp_other"}, "signer"),
        ({"aud": [CLIENT, "oaiapp_other"]}, "signer"),
        ({"azp": "oaiapp_other"}, "signer"),
        ({"exp": 1_700_000_000}, "signer"),
        ({"iat": 9_999_999_999}, "signer"),
        ({"nonce": "of another attempt"}, "signer"),
        ({"sub": " "}, "signer"),
    ],
)
def test_an_identity_that_is_not_proven(openai, tmp_path, claims, signer):
    openai.claims, openai.signer = claims, signer
    with pytest.raises(SignInRefused) as refused:
        go(openai, tmp_path)
    assert refused.value.code == "identity_not_valid"


def test_an_id_token_without_the_right_signature(openai):
    now = int(time.time())
    claims = {"iss": openai.url, "aud": CLIENT, "sub": "u", "nonce": "n"}
    claims |= {"iat": now, "exp": now + 60}
    good = jwt(claims)
    assert identity(good, CLIENT, "n")["sub"] == "u"
    head, body, signature = good.split(".")
    other = jwt(claims | {"sub": "x"}).split(".")[1]
    none = jwt(claims, alg="none").rsplit(".", 1)[0] + "."
    wrong = [f"{head}.{other}.{signature}", f"{head}.{body}.", none, jwt(claims, kid="k2")]
    for token in [*wrong, "a.b", "a.b.c", None, f"{head}.{body}.{signature[:-8]}"]:
        with pytest.raises(SignInRefused):
            identity(token, CLIENT, "n")


@pytest.mark.parametrize(
    "address",
    [
        "http://192.168.1.5:8080",
        "http://server.lan",
        "ftp://127.0.0.1",
        "https://user:x@app.example",
        "https://app.example/path",
        "127.0.0.1:8080",
        "http://localhost.attacker.example",
    ],
)
def test_a_sign_in_is_not_sent_over_an_open_connection(address):
    with pytest.raises(SignInRefused):
        _checked_address(address)
    assert _checked_address("http://127.0.0.1:8088/") == "http://127.0.0.1:8088"
    assert _checked_address("https://app.example") == "https://app.example"


# -- what the server keeps -------------------------------------------------------------------------


def test_a_sign_in_is_kept_privately_under_the_identifier_of_this_machine(openai, signed_in):
    record = openai.record()
    signed_in.path.unlink()
    signed_in.path.write_text(json.dumps(record))  # copied over SSH, readable for all
    signed_in.path.chmod(0o644)
    assert signed_in.state()["signed_in"]
    assert stat.S_IMODE(signed_in.path.stat().st_mode) == 0o600
    signed_in.take_in(record)
    kept = signed_in.read()
    assert kept.ext_agent_host_id == signed_in.host_id() != record["ext_agent_host_id"]
    assert "canary" not in repr(kept) + str(kept) + json.dumps(signed_in.state())
    assert signed_in.state()["email"] == EMAIL


def test_what_is_no_sign_in_is_not_taken(openai, tmp_path):
    kept = AccountFile(tmp_path / "a.json")
    good = openai.record()
    for change in (
        {"access_token": None},
        {"refresh_token": "two\nlines-of-it"},
        {"issuer": "https://attacker.example"},
        {"client_id": NEW_CLIENT},
        {"client_id": "a&b"},
        {"scopes": ["openid"]},
        {"expires_in": -1},
        {"saved_at": "yesterday"},
    ):
        with pytest.raises(SignInRefused) as refused:
            kept.take_in(good | change)
        assert "canary" not in str(refused.value) and refused.value.__cause__ is None
    for nothing in (None, [], "text", {}):
        with pytest.raises(SignInRefused):
            kept.take_in(nothing)
    assert not kept.path.exists()


def test_a_token_is_renewed_before_it_ends_and_only_once(openai, tmp_path):
    kept = AccountFile(tmp_path / "a.json")
    kept.take_in(openai.record(expires_in=200))
    old = kept.read()
    got = []
    threads = [threading.Thread(target=lambda: got.append(kept.access_token())) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    fresh = kept.read()
    assert set(got) == {fresh.access_token} != {old.access_token}
    ((path, form),) = openai.forms  # a refresh token works once
    assert path == "/api/accounts/oauth/token"
    assert form == {
        "grant_type": "refresh_token",
        "client_id": CLIENT,
        "refresh_token": old.refresh_token,
        "resource": "https://api.openai.com/v1",
    }
    assert fresh.refresh_token != old.refresh_token and fresh.email == EMAIL
    assert stat.S_IMODE(kept.path.stat().st_mode) == 0o600


@pytest.mark.parametrize("shape", [lambda c: {"error": c}, lambda c: {"error": {"code": c}}])
def test_a_sign_in_that_has_ended_is_forgotten(openai, tmp_path, shape):
    for code in ("invalid_grant", "refresh_token_expired", "refresh_token_reused"):
        kept = AccountFile(tmp_path / "a.json")
        kept.take_in(openai.record(expires_in=1))
        openai.token_error = (400, shape(code))
        with pytest.raises(ProviderError) as error:
            kept.access_token()
        assert (error.value.reason, error.value.code) == ("sign_in_needed", code)
        assert "canary" not in kept.path.read_text() and kept.secrets() == []
        state = kept.state()
        assert state["ended"] and not state["signed_in"] and state["email"] == EMAIL


def test_a_failure_that_may_pass_keeps_the_sign_in(openai, tmp_path):
    kept = AccountFile(tmp_path / "a.json")
    kept.take_in(openai.record(expires_in=200))
    before = kept.read()
    for error, reason in (
        ((503, b""), "overloaded"),
        ((500, b"<html>"), "provider_error"),
        ((400, {"error": "invalid_client"}), "plan_not_allowed"),
    ):
        openai.token_error = error
        with pytest.raises(ProviderError) as failure:
            kept.access_token(rejected=before.access_token)
        assert failure.value.reason == reason and kept.read() == before
    openai.token_error = (503, b"")
    assert kept.access_token() == before.access_token  # still good for some minutes


def test_signing_out(openai, signed_in):
    token = signed_in.read().refresh_token
    assert signed_in.sign_out() is True
    path, form = openai.forms[-1]
    assert path == "/api/accounts/oauth/revoke"
    assert form == {"token": token, "token_type_hint": "refresh_token", "client_id": CLIENT}
    assert not signed_in.path.exists() and signed_in.sign_out() is True
    host = signed_in.host_id()

    signed_in.take_in(openai.record())
    openai.revoke_status = 503
    assert signed_in.sign_out() is False  # and yet nothing is left here
    assert not signed_in.path.exists() and signed_in.host_id() == host


# -- the Responses API ----------------------------------------------------------------------------


def test_a_conversation_with_a_tool(openai, signed_in, tmp_path):
    asked = [REASONING, message("Miro."), call("list_studies")]
    openai.answers = [response(*asked), response(message("Hay un estudio."))]
    log = tmp_path / "audit.jsonl"
    registry = Registry(workspace(tmp_path / "ws"), caller="t")
    chat = ChatSession(registry, config(signed_in), audit_path=log)
    events = run(chat.send("hola"))
    assert kinds(events) == ["assistant_text", "tool_call", "tool_result", "assistant_text", "done"]
    assert [e.data["text"] for e in events if e.kind == "assistant_text"] == [
        "Miro.",
        "Hay un estudio.",
    ]

    headers, first = openai.requests[0]
    assert headers["Authorization"] == f"Bearer {signed_in.read().access_token}"
    # Nothing that the page lists as unsupported, and no role "system".
    assert set(first) == {"model", "instructions", "input", "tools", "store", "stream"}
    assert first["store"] is False and first["stream"] is True
    assert first["input"] == [{"role": "user", "content": "hola"}]
    (group,) = first["tools"]
    assert set(group) == {"type", "name", "description", "tools"} and group["type"] == "namespace"
    assert {t["name"] for t in group["tools"]} >= {"list_studies", "get_report"}
    for tool in group["tools"]:
        assert set(tool) == {"type", "name", "description", "parameters", "strict"}
        assert tool["type"] == "function" and tool["strict"] is False

    # Every item goes back as it came, then the result under the id of the call.
    second = openai.requests[1][1]["input"]
    assert second[0] == first["input"][0] and second[1:4] == asked
    assert set(second[4]) == {"type", "call_id", "output"} and second[4]["call_id"] == "call_1"
    assert second[4]["type"] == "function_call_output" and json.loads(second[4]["output"])["ok"]

    (line,) = [json.loads(x) for x in log.read_text().splitlines()]
    assert line["provider"] == KIND and line["tokens"] == {"input": 80, "output": 14}
    assert registry.session.worker.provider == KIND
    assert registry.session.worker.reported_model == "gpt-6.3-astra"


def test_a_picture_goes_with_the_result_of_its_call(signed_in):
    turn = UserTurn((("call_1", '{"ok":true}'),), ("mire",), (("call_1", b"\x89PNG"),))
    body = json.loads(make_provider(config(signed_in)).encode(Request("s", [], (turn,))))
    assert "tools" not in body
    result, said = body["input"]
    assert result["output"] == [
        {"type": "input_text", "text": '{"ok":true}'},
        {"type": "input_image", "image_url": "data:image/png;base64,iVBORw==", "detail": "auto"},
    ]
    assert said == {"role": "user", "content": "mire"}


def ask(kept, openai, *answers):
    openai.answers = list(answers)
    client = make_provider(config(kept))
    return client.send(client.encode(Request("s", [], (UserTurn(texts=("x",)),))))


def test_answers_in_the_other_forms(openai, signed_in):
    whole = response(message("Hola."), message("Sí."))
    whole[-1]["response"]["output"] = []  # then the items of the stream count
    assert ask(signed_in, openai, whole).text == "Hola.\n\nSí."
    cut = response(
        message("Ho"), status="incomplete", incomplete_details={"reason": "max_output_tokens"}
    )
    assert ask(signed_in, openai, cut).stop == "cut_off"
    reply = ask(signed_in, openai, response(call("a"), call("b", call_id="call_2")))
    assert reply.stop == "tools" and [c.name for c in reply.calls] == ["a", "b"]


REFUSAL = {**message(""), "content": [{"type": "refusal", "refusal": "no"}]}


@pytest.mark.parametrize(
    ("answer", "reason", "attempts"),
    [
        (failed("subscription_sharing_usage_limit_exceeded"), "plan_limit", 1),
        (failed("subscription_sharing_usage_unavailable"), "overloaded", 1),
        (failed("context_length_exceeded"), "context_too_long", 1),
        (failed("server_error"), "provider_error", 1),
        ([{"type": "error", "code": "rate_limit_exceeded", "message": "m"}], "rate_limit", 1),
        (response(message("half"))[:-1], "malformed_reply", 1),  # it ended without its last event
        (response(status="completed", output=[7]), "malformed_reply", 1),
        (response(call("a", namespace="crm")), "malformed_reply", 1),
        (response(call("a"), call("b")), "malformed_reply", 1),
        (response(REFUSAL | {"type": "reasoning"}, REFUSAL | {"type": "x"}), None, 1),
        (response(status="incomplete", incomplete_details={"reason": "content_filter"}), "refusal", 1),
        ((400, {"error": {"code": "subscription_sharing_unsupported_capability"}}), "rejected_request", 1),
        ((403, {"error": {"code": "subscription_sharing_user_not_eligible"}}), "plan_not_allowed", 1),
        ((403, {"error": {"code": "chatpass_v2_scope_not_authorized"}}), "plan_not_allowed", 1),
        ((403, {"detail": "canary-of-openai"}), "plan_not_allowed", 1),
        ((404, {"error": {"code": "model_not_found"}}), "model_not_found", 1),
        ((429, {"error": {"code": "subscription_sharing_usage_limit_exceeded"}}), "plan_limit", 1),
        ((503, {"detail": "canary-of-openai"}), "overloaded", 3),
        ((503, {"error": {"code": "subscription_sharing_user_unavailable"}}), "overloaded", 3),
    ],
)  # fmt: skip
def test_failures(openai, signed_in, answer, reason, attempts):
    if reason is None:  # items of a kind that this program does not know are no text
        assert ask(signed_in, openai, answer).text == ""
        return
    with pytest.raises(ProviderError) as error:
        ask(signed_in, openai, *[answer] * attempts)
    assert error.value.reason == reason and reason in REASONS
    assert len(openai.requests) == attempts and "canary" not in str(error.value)
    assert signed_in.state()["signed_in"]  # no such failure ends the sign-in


def test_a_refusal_in_words(openai, signed_in):
    answer = response(message("x"))
    answer[-1]["response"]["output"] = [REFUSAL]
    with pytest.raises(ProviderError) as error:
        ask(signed_in, openai, answer)
    assert error.value.reason == "refusal"


def test_every_code_has_a_reason_with_words():
    assert set(_BY_CODE.values()) <= set(REASONS)


def test_a_token_that_was_withdrawn_is_renewed_once(openai, signed_in):
    old = signed_in.read()
    openai.access.clear()
    assert ask(signed_in, openai, response(message("Hola."))).text == "Hola."
    assert signed_in.read().access_token != old.access_token

    openai.access.clear()
    openai.tokens = lambda: {
        **old.model_dump(mode="json"),
        "scope": openai.granted,
    }  # renewed, still refused
    forms = len(openai.forms)
    with pytest.raises(ProviderError) as error:
        ask(signed_in, openai)
    assert error.value.reason == "sign_in_needed" and len(openai.forms) == forms + 1


def test_the_person_reads_what_to_do_at_the_limit_and_can_go_on(openai, signed_in, tmp_path):
    openai.answers = [
        failed("subscription_sharing_usage_limit_exceeded"),
        response(message("Hola.")),
    ]
    chat = ChatSession(Registry(workspace(tmp_path / "ws"), caller="t"), config(signed_in))
    error = only(run(chat.send("hola")), "error")
    assert error["reason"] == "plan_limit" and error["retry"]
    assert error["code"] == "subscription_sharing_usage_limit_exceeded"
    assert "ChatGPT" in error["text"]["en"] and "ChatGPT" in error["text"]["es"]
    assert run(chat.resume())[-1].data["outcome"] == "answered"


def test_without_a_sign_in_nothing_is_sent(openai, tmp_path):
    kept = AccountFile(tmp_path / "a.json")
    for ask_it in (lambda: ask_provider(config(kept)), lambda: plan_models(config(kept))):
        try:
            assert ask_it()["reason"] == "sign_in_needed"
        except ProviderError as error:
            assert error.reason == "sign_in_needed"
    assert openai.requests == [] and openai.forms == []


def test_the_test_of_the_connection_and_the_models(openai, signed_in):
    openai.answers = [response(message("OK"))]
    assert ask_provider(config(signed_in))["ok"]
    assert plan_models(config(signed_in)) == [
        {"slug": "gpt-6.2-sol", "display_name": "GPT-6.2 Sol"},
        {"slug": "gpt-6.3-astra", "display_name": "GPT-6.3 Astra"},
    ]
    openai.models = [{"slug": "a"}]
    with pytest.raises(ProviderError):
        plan_models(config(signed_in))


def test_no_token_in_a_request_a_log_or_an_event(openai, signed_in, tmp_path):
    ws, log = workspace(tmp_path / "ws", OPEN), tmp_path / "audit.jsonl"
    chat = ChatSession(Registry(ws, caller="t"), config(signed_in), audit_path=log)
    tokens = signed_in.secrets()
    for token in tokens:  # pasted by the person
        assert only(run(chat.send(f"mi clave es {token}")), "error")["reason"] == "private_text"
    assert openai.requests == []
    openai.answers = [response(call("list_studies")), (401, {"detail": "x"}), (401, {})]
    events = run(chat.send("hola"))
    tokens += signed_in.secrets()
    said = json.dumps([e.data for e in events]) + repr(chat.__dict__) + repr(config(signed_in))
    written = b"".join(p.read_bytes() for p in ws.root.rglob("*") if p.is_file())
    sent = json.dumps([body for _, body in openai.requests])
    for token in tokens:
        assert token not in said + sent + log.read_text() and token.encode() not in written


@pytest.mark.parametrize(
    "bad",
    [
        {},
        {"api_key": "sk-something-long"},
        {"base_url": "https://attacker.example/v1"},
    ],
)
def test_settings_that_cannot_work(tmp_path, bad):
    fields = {"account_file": tmp_path / "a.json"} | bad if bad else {}
    with pytest.raises(ValueError):
        ProviderConfig(KIND, "gpt-6.3-astra", **fields)
    with pytest.raises(ValueError):
        ProviderConfig("openai", "m", api_key="sk-something", account_file=tmp_path / "a.json")


def test_the_address_shown_to_the_person_holds_no_secret(openai, tmp_path):
    said = []
    sign_in(tmp_path, open_browser=openai.browser(), say=said.append, patience_s=5)
    (url,) = re.findall(r"http\S+", said[0])
    query = parse_qs(urlsplit(url).query)
    assert "code_verifier" not in query and "canary" not in url and "id_token_hint" not in query
