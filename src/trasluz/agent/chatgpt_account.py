"""The ChatGPT account that pays for the ``openai_chatgpt_plan`` provider: who signed in, the tokens,
and how they are renewed, checked and given up.

A person signs in on the page of the application or with a command on their own computer
(``chatgpt_signin.py``); the server keeps the result and renews it. Read on 2026-12-27, below
https://developers.openai.com/siwc/token-sharing-open-source : ``sign-in``,
``profiles-and-sessions``, ``token-reference``, ``errors-and-recovery``. Not tried against the real
service (docs/agent.md).

A token leaves this module for OpenAI's own addresses only. None is in a ``repr``, an error or a log.
"""

from __future__ import annotations

import base64
import fcntl
import hashlib
import hmac
import json
import os
import re
import tempfile
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from .events import is_retryable
from .messages import ProviderError

#: OpenAI's authorization server. Tests put their own here.
ISSUER = "https://auth.openai.com"
RESOURCE = "https://api.openai.com/v1"
#: Without this one the account may be known, and its plan may not be used.
PLAN_SCOPE = "chatgpt.tokens.use.direct"
SCOPES = f"openid profile email offline_access resource.invoke {PLAN_SCOPE}"
#: Where a first registration begins. Never the client ID of an account.
NEW_CLIENT = "dynamic_agent_client"
#: "Refresh tokens are valid for 30 days", and each renewal gives a new one.
SIGN_IN_LASTS = timedelta(days=30)
#: An access token lasts an hour. It is renewed when less than this is left.
_EARLY_S = 300
_TIMEOUT_S = 30.0
#: For the clocks of two computers.
_LEEWAY_S = 60
#: ``errors-and-recovery``: after one of these the refresh token is of no use any more.
_ENDED = frozenset(
    {
        "invalid_grant",
        "invalid_refresh_token",
        "token_expired",
        "refresh_token_expired",
        "refresh_token_invalidated",
        "refresh_token_reused",
    }
)
_TOKEN = re.compile(r"[!-~]{8,20000}")
_FORM = {"Content-Type": "application/x-www-form-urlencoded"}


class SignInRefused(ValueError):
    """``code`` names the reason. Never holds what was received."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


class Account(BaseModel):
    """The credential record, with the names that OpenAI's page gives its fields.

    The ID token of that page is left out: it is needed once, to see who signed in.
    """

    model_config = ConfigDict(extra="ignore", frozen=True, hide_input_in_errors=True)

    email: str | None = Field(default=None, max_length=320)
    issuer: str
    subject: str = Field(min_length=1, max_length=500)
    client_id: str = Field(pattern=r"^[A-Za-z0-9._:-]{1,200}$")
    ext_agent_host_id: str = Field(pattern=r"^(urn:|did:key:)[!-~]{1,300}$")
    #: None once the sign-in has ended; the name stays, so that the page can say whose it was.
    access_token: str | None = Field(default=None, repr=False)
    refresh_token: str | None = Field(default=None, repr=False)
    token_type: str = "Bearer"
    expires_in: int = Field(gt=0, le=366 * 86_400)
    scopes: tuple[str, ...]
    saved_at: datetime

    @field_validator("access_token", "refresh_token")
    @classmethod
    def _is_token(cls, value: str | None) -> str | None:
        if value is not None and not _TOKEN.fullmatch(value):
            raise ValueError("not a token")  # a line break would end up in a header
        return value

    @field_validator("saved_at")
    @classmethod
    def _has_zone(cls, value: datetime) -> datetime:
        return value if value.tzinfo else value.replace(tzinfo=UTC)

    @property
    def signed_in(self) -> bool:
        return self.refresh_token is not None and self.access_token is not None

    @property
    def may_use_plan(self) -> bool:
        return PLAN_SCOPE in self.scopes

    @property
    def ends(self) -> datetime:
        """When the sign-in is over if nothing renews it before."""
        return self.saved_at + SIGN_IN_LASTS

    def seconds_left(self) -> float:
        return (self.saved_at + timedelta(seconds=self.expires_in) - _now()).total_seconds()


def _now() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


def new_host_id() -> str:
    return f"urn:uuid:{uuid.uuid4()}"


def write_private(path: Path, text: str) -> None:
    """Replaces a file in one step. Only its owner can read it, also while it is written."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")  # mode 0600
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(name, path)
    except BaseException:
        with suppress(OSError):
            os.unlink(name)
        raise


# -- asking the authorization server ----------------------------------------------------------------


def _ask(
    method: str, url: str, form: dict[str, str] | None = None, timeout_s: float = _TIMEOUT_S
) -> tuple[int, dict[str, Any]]:
    """Status and JSON object of the answer, empty if it was none."""
    from .providers._http import exchange  # only who asks loads what can open a connection

    body = urlencode(form).encode() if form is not None else None
    status, _, data = exchange(method, url, _FORM if form is not None else {}, body, timeout_s)
    try:
        said = json.loads(data)
    except (ValueError, RecursionError):
        said = None
    return status, said if isinstance(said, dict) else {}


def _token(form: dict[str, str]) -> tuple[int, dict[str, Any]]:
    return _ask("POST", f"{ISSUER}/api/accounts/oauth/token", {**form, "resource": RESOURCE})


def _code(said: dict[str, Any]) -> str | None:
    """OAuth gives the code as ``error``, the API as ``error.code``. The pages show neither shape
    for the token endpoint, so both are read."""
    error = said.get("error")
    code = error.get("code") or error.get("type") if isinstance(error, dict) else error
    return code if isinstance(code, str) and re.fullmatch(r"[a-z][a-z_]{0,59}", code) else None


def _part(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


#: DER of "SHA-256" in front of the digest (RFC 8017, 9.2).
_SHA256 = bytes.fromhex("3031300d060960864801650304020105000420")


def _signed(message: bytes, signature: bytes, key: dict[str, Any]) -> bool:
    """RS256. Checking a signature handles nothing secret, so plain integers are enough."""
    n, e = (int.from_bytes(_part(key[name])) for name in ("n", "e"))
    length = (n.bit_length() + 7) // 8
    if n.bit_length() < 2048 or e < 3 or e % 2 == 0 or len(signature) != length:
        return False
    ending = b"\x00" + _SHA256 + hashlib.sha256(message).digest()
    wanted = b"\x00\x01" + b"\xff" * (length - 2 - len(ending)) + ending
    return hmac.compare_digest(pow(int.from_bytes(signature), e, n).to_bytes(length), wanted)


def identity(id_token: Any, client_id: str, nonce: str) -> dict[str, Any]:
    """The claims of an ID token that OpenAI signed for this client and this attempt."""
    refused = SignInRefused("identity_not_valid")
    if not isinstance(id_token, str) or id_token.count(".") != 2:
        raise refused
    head, body, signature = id_token.split(".")
    try:
        header, claims = json.loads(_part(head)), json.loads(_part(body))
        if header.get("alg") != "RS256" or not header.get("kid"):
            raise refused
        # The keys come from the issuer, never from an address inside the token.
        _, said = _ask("GET", f"{ISSUER}/.well-known/jwks.json")
        keys = [k for k in said.get("keys", []) if k.get("kid") == header["kid"]]
        if len(keys) != 1 or keys[0].get("kty") != "RSA" or keys[0].get("use", "sig") != "sig":
            raise refused
        if not _signed(f"{head}.{body}".encode(), _part(signature), keys[0]):
            raise refused
        meant_for = claims["aud"] if isinstance(claims["aud"], list) else [claims["aud"]]
        now = time.time()
        fits = (
            claims["iss"] == ISSUER
            and client_id in meant_for
            and claims.get("azp", client_id if len(meant_for) == 1 else None) == client_id
            and claims["exp"] > now - _LEEWAY_S
            and claims["iat"] < now + _LEEWAY_S
            and hmac.compare_digest(claims["nonce"].encode(), nonce.encode())
            and isinstance(claims["sub"], str)
            and claims["sub"].strip()
        )
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
        raise refused from None
    if not fits:
        raise refused
    return claims


def exchange_code(
    code: str, verifier: str, client_id: str, redirect_uri: str, nonce: str, host_id: str
) -> Account:
    """The account behind an authorization code. It may still lack the permission to use the plan:
    ``may_use_plan``. Raises :class:`SignInRefused` or :class:`ProviderError`."""
    form = {
        "grant_type": "authorization_code",
        "client_id": client_id,
        "code": code,
        "code_verifier": verifier,
        "redirect_uri": redirect_uri,
    }
    status, said = _token(form)
    if status != 200:
        raise SignInRefused("code_not_accepted")
    claims = identity(said.get("id_token"), client_id, nonce)
    email = claims.get("email")
    account = _record(
        said,
        email=email if isinstance(email, str) else None,
        issuer=ISSUER,
        subject=claims["sub"],
        client_id=client_id,
        ext_agent_host_id=host_id,
    )
    if account.may_use_plan and not account.signed_in:
        raise SignInRefused("answer_not_valid")  # without a refresh token it would end in an hour
    return account


def _record(said: dict[str, Any], **known: Any) -> Account:
    scope = said.get("scope")
    if isinstance(scope, str):  # a renewal may leave it out: then the grant is as it was
        known["scopes"] = tuple(scope.split())
    tokens = {k: said[k] for k in ("access_token", "refresh_token", "expires_in") if k in said}
    if str(said.get("token_type", "Bearer")).lower() != "bearer":
        raise SignInRefused("answer_not_valid")
    try:
        return Account.model_validate({**known, **tokens, "saved_at": _now()})
    except ValidationError:
        raise SignInRefused("answer_not_valid") from None


def revoke(account: Account) -> bool:
    """Ends the session at OpenAI. False if that could not be confirmed."""
    if account.refresh_token is None:
        return True
    form = {
        "token": account.refresh_token,
        "token_type_hint": "refresh_token",
        "client_id": account.client_id,
    }
    for wait in (0, 0.5, 2):
        time.sleep(wait)
        with suppress(ProviderError):
            _, said = _ask("GET", f"{ISSUER}/.well-known/openid-configuration", timeout_s=10)
            url = said.get("revocation_endpoint")
            if not isinstance(url, str) or not url.startswith(f"{ISSUER}/"):
                continue
            status, _ = _ask("POST", url, form, timeout_s=10)  # a person is waiting
            if status < 500:
                return status == 200
    return False


# -- what the server keeps ------------------------------------------------------------------------


class AccountFile:
    """One account in one file (0600). Safe to use from several threads and processes: a refresh
    token works once, so only one of them renews at a time."""

    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def _locked(self) -> Iterator[None]:
        path = self.path.with_name(f".{self.path.name}.lock")
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT, 0o600)
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX)
            yield
        finally:
            os.close(descriptor)

    def read(self) -> Account | None:
        """None if nobody signed in, or if the file is not one that this program can use."""
        try:
            if self.path.stat().st_mode & 0o077:  # copied by hand
                self.path.chmod(0o600)
            account = Account.model_validate_json(self.path.read_bytes())
        except (OSError, ValidationError):
            return None
        return account if account.issuer == ISSUER else None

    def _write(self, account: Account) -> None:
        # The identifier belongs to this machine: one that came with a copied file is not taken over.
        kept = account.model_copy(update={"ext_agent_host_id": self.host_id()})
        write_private(self.path, kept.model_dump_json(indent=1) + "\n")

    def host_id(self) -> str:
        """The stable name of this machine for OpenAI. It says nothing about it, and stays."""
        path = self.path.with_name("chatgpt-host-id")
        with suppress(OSError):
            return path.read_text(encoding="ascii").strip()
        made = new_host_id()
        write_private(path, made + "\n")
        return made

    def state(self) -> dict[str, Any]:
        """For a page: who is signed in and until when. No token, and nothing of one."""
        account = self.read()
        usable = account is not None and account.signed_in and account.may_use_plan
        over = usable and account.ends <= _now()
        return {
            "signed_in": usable and not over,
            "email": account.email if account else None,
            "ends": account.ends.date().isoformat() if usable else None,
            "ended": account is not None and (not account.signed_in or over),
        }

    def take_in(self, record: Any) -> None:
        """Keeps a sign-in that was made on another computer. :class:`SignInRefused` if it is
        none that can be used."""
        try:
            account = Account.model_validate(record)
        except ValidationError:
            raise SignInRefused("not_a_sign_in") from None
        if account.issuer != ISSUER or not account.signed_in or account.client_id == NEW_CLIENT:
            raise SignInRefused("not_a_sign_in")
        if not account.may_use_plan:
            raise SignInRefused("plan_not_allowed")
        with self._locked():
            self._write(account)

    def secrets(self) -> list[str]:
        account = self.read()
        return [t for t in (account.access_token, account.refresh_token) if t] if account else []

    def access_token(self, rejected: str | None = None) -> str:
        """A token that is good for some minutes, renewed if need be. ``rejected`` is one that the
        provider did not accept. Raises :class:`ProviderError` only."""
        try:
            with self._locked():
                account = self.read()
                if account is None or not account.signed_in:
                    raise ProviderError("sign_in_needed")
                if not account.may_use_plan:
                    raise ProviderError("plan_not_allowed")
                left = account.seconds_left()
                good = account.access_token != rejected
                if good and left > _EARLY_S:
                    return account.access_token
                try:
                    return self._renew(account)
                except ProviderError as error:
                    if good and left > 0 and is_retryable(error.reason):
                        return account.access_token
                    raise
        except OSError:  # the folder cannot be written, so a renewed token would be lost
            raise ProviderError("internal_error") from None

    def _renew(self, account: Account) -> str:
        form = {
            "grant_type": "refresh_token",
            "client_id": account.client_id,
            "refresh_token": account.refresh_token,
        }
        status, said = _token(form)
        if status != 200:
            code = _code(said)
            if code in _ENDED:
                gone = {"access_token": None, "refresh_token": None}
                self._write(account.model_copy(update=gone))
                raise ProviderError("sign_in_needed", status=status, code=code)
            # Anything else may pass, so the tokens stay.
            reason = "plan_not_allowed" if code == "invalid_client" else "provider_error"
            reason = {429: "rate_limit", 503: "overloaded"}.get(status, reason)
            raise ProviderError(reason, status=status, code=code)
        known = account.model_dump(
            exclude={"access_token", "expires_in", "saved_at"}  # a refresh token may be good twice
        )
        try:
            fresh = _record(said, **known)
        except SignInRefused:
            raise ProviderError("malformed_reply") from None
        if not fresh.signed_in:
            raise ProviderError("malformed_reply")
        self._write(fresh)
        if not fresh.may_use_plan:
            raise ProviderError("plan_not_allowed")
        return fresh.access_token

    def sign_out(self) -> bool:
        """Forgets the tokens in any case. False if OpenAI did not confirm the end of the session:
        then the person can disconnect the application in the settings of ChatGPT."""
        with self._locked():
            account = self.read()
            try:
                return account is None or revoke(account)
            finally:
                self.path.unlink(missing_ok=True)
