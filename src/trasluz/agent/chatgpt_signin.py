"""Signing in with ChatGPT: one attempt (:class:`Attempt`), and the two ways to make it.

The browser comes back to 127.0.0.1, which is the computer it runs on.

- The page of the application (``trasluz.app.signin``) makes the attempt on the server. If the
  browser runs on another computer, the person carries the address it came back to over by hand.
- ``trasluz chatgpt-signin`` makes it on the person's own computer and hands the credential to the
  server, as OpenAI describes it for an application on another machine
  (https://developers.openai.com/siwc/token-sharing-open-source/self-hosted-vms, read 2026-12-27).
  That computer keeps no token.

Whoever makes the attempt keeps their own identifier and the client ID that OpenAI gave this
application for the account, because a later sign-in has to use the same ones.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import json
import secrets
import sys
import time
import webbrowser
from collections.abc import Callable
from contextlib import suppress
from getpass import getpass
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

from . import chatgpt_account as account
from .chatgpt_account import Account, SignInRefused
from .messages import ProviderError

#: The name the person sees at OpenAI. The same in every installation.
APP_NAME = "open3DviewDoctor"
FOLDER = Path.home() / ".config" / "trasluz"
#: OpenAI's example. If it is taken, any free one: "only the port may vary".
_PORT = 1455
_CALLBACK = "/auth/callback"
#: Where the browser comes back to if nothing listens there and the person copies the address.
UNHEARD = f"http://127.0.0.1:{_PORT}{_CALLBACK}"
_LONGEST_ADDRESS = 10_000
_PATIENCE_S = 600.0

_WORDS = {
    "declined": "You did not allow the use of your ChatGPT plan, so there is nothing to hand over. "
    "Run the command again to be asked again, or use an API key instead.",
    "no_callback": "No answer came from the browser in time.",
    "failed": "OpenAI ended the sign-in with an error.",
    "callback_not_valid": "The answer from the browser is not one to this sign-in.",
    "other_client": "The answer is for another registration than the one of this account.",
    "other_account": "You signed in with another account than last time. If you want that, run the "
    "command with --new-account.",
    "code_not_accepted": "OpenAI did not accept the code of this sign-in. Run the command again.",
    "identity_not_valid": "The proof of who signed in is not valid. Nothing was kept.",
    "answer_not_valid": "OpenAI's answer does not have the documented form. Nothing was kept.",
    "address": "Give the address of the application as https://... or, through an SSH tunnel, as "
    "http://127.0.0.1:PORT. The sign-in is not sent over an open connection.",
    "wrong_password": "The application did not accept the password.",
    "not_the_application": "At this address there is no application that can take a sign-in.",
    "not_taken": "The application did not take the sign-in.",
}


def _answer(query: str) -> dict[str, str]:
    """What the browser brings back. A name that is there twice says nothing."""
    try:
        return {k: v[0] for k, v in parse_qs(query, max_num_fields=30).items() if len(v) == 1}
    except ValueError:
        return {}


class Listener(HTTPServer):
    """Waits on this computer for one browser to come back with the answer to one attempt."""

    allow_reuse_address = False

    def __init__(self, state: str, goodbye: str):
        """``goodbye`` is what the person reads in the browser then."""
        self.state, self.goodbye = state, goodbye
        self.answer: dict[str, str] | None = None
        try:
            super().__init__(("127.0.0.1", _PORT), _Callback)
        except OSError:
            super().__init__(("127.0.0.1", 0), _Callback)
        self.timeout = 1.0

    @property
    def redirect_uri(self) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}{_CALLBACK}"

    def wait(
        self, patience_s: float, given_up: Callable[[], bool] = lambda: False
    ) -> dict[str, str]:
        end = time.monotonic() + patience_s
        while self.answer is None:
            if time.monotonic() > end or given_up():
                raise SignInRefused("no_callback")
            self.handle_request()
        return self.answer


class _Callback(BaseHTTPRequestHandler):
    server: Listener
    timeout = 3  # a browser may open a connection and say nothing

    def do_GET(self) -> None:
        parts = urlsplit(self.path)
        given = _answer(parts.query)
        if parts.path != _CALLBACK:
            return self._say(404, "Not found.")
        # Another page or program can call this address too. It does not know the state, and it
        # does not end the wait for the real answer.
        if not hmac.compare_digest(given.get("state", "").encode(), self.server.state.encode()):
            return self._say(400, "This is not the answer to the sign-in that is waiting.")
        self.server.answer = given
        self._say(200, self.server.goodbye)

    def _say(self, status: int, text: str) -> None:
        data = f"<!doctype html><meta charset=utf-8><title>{APP_NAME}</title><p>{text}".encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *_: Any) -> None:
        """The address holds the code."""


def remembered(path: Path) -> dict[str, Any]:
    """What this computer knows of earlier sign-ins: ``host_id``, and ``client_id``, ``subject``,
    ``email`` and ``declined`` of the account. Empty if there was none."""
    try:
        known = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return known if isinstance(known, dict) and isinstance(known.get("host_id"), str) else {}


class Attempt:
    """One sign-in, from the address that the browser opens to the account that comes of it. Its
    secrets are in this object only. ``memory`` is the file of :func:`remembered`."""

    def __init__(self, memory: Path, *, host_id: str | None = None, new_account: bool = False):
        known = remembered(memory)
        if not known or (host_id and known["host_id"] != host_id):
            # A registration belongs to the computer it was made for.
            known = {"host_id": host_id or account.new_host_id()}
            _remember(memory, known)  # before the first sign-in, as the page asks
        self._memory = memory
        self._known = {"host_id": known["host_id"]} if new_account else known
        self.state, self._nonce, self._verifier = (secrets.token_urlsafe(48) for _ in range(3))
        self._uri = ""

    def address(self, redirect_uri: str) -> str:
        """Where the person signs in. It holds no secret: only the hash of the verifier."""
        self._uri = redirect_uri
        proof = base64.urlsafe_b64encode(hashlib.sha256(self._verifier.encode()).digest())
        proof = proof.decode().rstrip("=")
        return _authorize_url(self._known, redirect_uri, self.state, self._nonce, proof)

    def answer_in(self, address: str) -> dict[str, str]:
        """The answer in an address that a person copied out of the browser. Refused unless it is
        the whole answer to this very attempt."""
        refused = SignInRefused("callback_not_valid")
        address = address.strip()
        if len(address) > _LONGEST_ADDRESS:
            raise refused
        # Some browsers leave the scheme out where they show an address.
        base, _, query = address.partition("?")
        if base not in (self._uri, self._uri.removeprefix("http://")):
            raise refused
        given = _answer(query.partition("#")[0])
        right = hmac.compare_digest(given.get("state", "").encode(), self.state.encode())
        if not right or not ("code" in given or "error" in given):
            raise refused
        return given

    def finish(self, answer: dict[str, str]) -> Account:
        """The account behind an answer whose ``state`` was found to be the one of this attempt.
        Raises :class:`SignInRefused` or :class:`ProviderError`. To be called once."""
        known = self._known
        if answer.get("iss", account.ISSUER) != account.ISSUER:
            raise SignInRefused("callback_not_valid")
        if "error" in answer:
            if answer["error"] != "access_denied":
                raise SignInRefused("failed")
            _remember(self._memory, {**known, "declined": True})
            raise SignInRefused("declined")
        issued = answer.get("client_id")
        if known.get("client_id"):
            if issued not in (None, known["client_id"]):
                raise SignInRefused("other_client")
            issued = known["client_id"]
        if not answer.get("code") or not issued or issued == account.NEW_CLIENT:
            raise SignInRefused("callback_not_valid")

        found = account.exchange_code(
            answer["code"], self._verifier, issued, self._uri, self._nonce, known["host_id"]
        )
        if known.get("subject") not in (None, found.subject):
            account.revoke(found)
            raise SignInRefused("other_account")
        kept = {"host_id": known["host_id"], "client_id": issued}
        kept |= {"subject": found.subject, "email": found.email}
        if not found.may_use_plan:
            _remember(self._memory, {**kept, "declined": True})
            account.revoke(found)
            raise SignInRefused("declined")
        _remember(self._memory, kept)
        return found


def _remember(path: Path, known: dict[str, Any]) -> None:
    account.write_private(path, json.dumps(known, indent=1) + "\n")


def _authorize_url(known: dict[str, Any], uri: str, state: str, nonce: str, proof: str) -> str:
    client_id = known.get("client_id")
    asked = {
        "client_id": client_id or account.NEW_CLIENT,
        "ext_agent_host_id": known["host_id"],
        "response_type": "code",
        "redirect_uri": uri,
        "scope": account.SCOPES,
        "resource": account.RESOURCE,
        "state": state,
        "nonce": nonce,
        "code_challenge_method": "S256",
        "code_challenge": proof,
    }
    if not client_id:
        asked["agent_name_hint"] = APP_NAME
    elif known.get("email"):
        asked["login_hint"] = known["email"]
    if known.get("declined"):  # only after a refusal: the person asked for it again
        asked["prompt"] = "consent"
    return f"{account.ISSUER}/api/accounts/authorize?{urlencode(asked)}"


# -- the command -----------------------------------------------------------------------------------


def sign_in(
    folder: Path = FOLDER,
    *,
    new_account: bool = False,
    open_browser: Callable[[str], Any] = webbrowser.open,
    say: Callable[[str], Any] = print,
    patience_s: float = _PATIENCE_S,
) -> Account:
    """The whole sign-in on this computer. Raises :class:`SignInRefused` or
    :class:`ProviderError`."""
    attempt = Attempt(folder / "chatgpt.json", new_account=new_account)
    goodbye = "You can close this page and go back to the terminal."
    with Listener(attempt.state, goodbye) as listener:
        url = attempt.address(listener.redirect_uri)
        say(f"Continue with ChatGPT in the browser. If it did not open, go to:\n\n{url}\n")
        open_browser(url)
        answer = listener.wait(patience_s)
    return attempt.finish(answer)


# -- handing it over --------------------------------------------------------------------------------


def _checked_address(url: str) -> str:
    """https, or this computer itself: the other end of an SSH tunnel."""
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
        _ = parts.port
    except ValueError:
        raise SignInRefused("address") from None
    here = host == "localhost"
    with suppress(ValueError):
        here = here or ipaddress.ip_address(host).is_loopback
    extra = parts.username or parts.password or parts.query or parts.fragment
    if not host or extra or parts.path not in ("", "/"):
        raise SignInRefused("address")
    if parts.scheme != "https" and not (parts.scheme == "http" and here):
        raise SignInRefused("address")
    return f"{parts.scheme}://{parts.netloc}"


class Application:
    """The running application, as a page would talk to it: log in, one change, log out."""

    def __init__(self, address: str, password: str):
        self._address = _checked_address(address)
        self._headers = {"Content-Type": "application/json", "X-CSRF-Token": "none"}
        status, headers, said = self._ask("POST", "login", {"password": password})
        if status in (403, 429):
            raise SignInRefused("wrong_password")
        cookie = (headers.get("Set-Cookie") or "").partition(";")[0]
        if status != 200 or not cookie or not isinstance(said.get("csrf"), str):
            raise SignInRefused("not_the_application")
        self._headers |= {"Cookie": cookie, "X-CSRF-Token": said["csrf"]}

    def _ask(self, method: str, path: str, data: dict[str, Any]) -> tuple[int, Any, dict]:
        from .providers._http import exchange

        url, body = f"{self._address}/api/{path}", json.dumps(data).encode()
        status, headers, raw = exchange(method, url, self._headers, body, 60.0)
        try:
            said = json.loads(raw)
        except (ValueError, RecursionError):
            said = None
        return status, headers, said if isinstance(said, dict) else {}

    def hand_over(self, found: Account) -> None:
        status, _, _ = self._ask("PUT", "settings/chatgpt", {"account": _record(found)})
        if status != 200:
            raise SignInRefused("not_the_application" if status == 404 else "not_taken")

    def close(self) -> None:
        with suppress(ProviderError):
            self._ask("POST", "logout", {})


def _record(found: Account) -> dict[str, Any]:
    return found.model_dump(mode="json")


def run(send_to: str | None = None, out: Path | None = None, new_account: bool = False) -> int:
    """The command. 0: handed over or written. 3: refused, with the reason."""
    application = None
    out = out or FOLDER / "chatgpt-account.json"
    try:
        if send_to:  # first, so that no sign-in is made that then has nowhere to go
            _checked_address(send_to)
            application = Application(send_to, getpass(f"password of the application {send_to}: "))
        found = sign_in(new_account=new_account)
        who = found.email or "an account without an address"
        if application:
            try:
                application.hand_over(found)
            except (SignInRefused, ProviderError) as error:
                print(f"{_words(error)} It is written to a file instead.", file=sys.stderr)
            else:
                print(f"signed in as {who}. The application has the sign-in; this computer keeps")
                print("no part of it that could be used. Choose a model in the settings there.")
                return 0
        account.write_private(out, json.dumps(_record(found), indent=1) + "\n")
        print(f"signed in as {who}. The sign-in is in {out}")
        print("Whoever has this file can use the plan. Give it to the application in one of these")
        print("two ways, then delete it here:")
        print("  - in the application's settings, under the ChatGPT plan, choose this file; or")
        print("  - copy it over SSH into the data directory of the application, with the name")
        print("    chatgpt-account.json, owned by the user that runs the application.")
        return 0
    except (SignInRefused, ProviderError) as error:
        print(_words(error), file=sys.stderr)
        return 3
    except KeyboardInterrupt:
        print("stopped; nothing was kept", file=sys.stderr)
        return 3
    finally:
        if application:
            application.close()


def _words(error: SignInRefused | ProviderError) -> str:
    if isinstance(error, SignInRefused):
        return _WORDS.get(error.code, error.code)
    return {
        "timeout": "No answer came in time.",
        "unreachable": "The other side could not be reached.",
    }.get(error.reason, f"That did not work ({error.reason}).")
