"""One person, one password: a hash on disk, sessions in memory.

A restart ends every session. Nothing here logs a password, a cookie or a token.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from http.cookies import CookieError, SimpleCookie
from pathlib import Path

from .files import write_private

COOKIE = "trasluz_session"
MIN_PASSWORD = 10
MAX_PASSWORD = 1024
IDLE_S = 12 * 3600
LONGEST_S = 7 * 24 * 3600
#: Wrong passwords in a row before the next try has to wait, and the longest wait.
FREE_TRIES = 5
LONGEST_WAIT_S = 300
_MAX_SESSIONS = 20
_SCRYPT = {"n": 2**15, "r": 8, "p": 1, "maxmem": 64 * 1024 * 1024}


class PasswordRefused(ValueError):
    """Too short or too long."""


class TooManyTries(RuntimeError):
    def __init__(self, seconds: float):
        self.seconds = max(1, round(seconds))
        super().__init__(f"wait {self.seconds} s")


@dataclass
class LoginSession:
    csrf: str
    created: float
    seen: float


def _derive(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    options = {"n": n, "r": r, "p": p, "maxmem": _SCRYPT["maxmem"]}
    return hashlib.scrypt(password.encode(), salt=salt, dklen=32, **options)


class Auth:
    """The password file is ``{"kdf": "scrypt", "n", "r", "p", "salt", "hash"}``, mode 0600."""

    def __init__(self, path: Path, clock: Callable[[], float] = time.monotonic):
        self._path = path
        self._clock = clock
        self._lock = threading.Lock()
        self._sessions: dict[str, LoginSession] = {}
        self._failed = 0
        self._wait_until = 0.0
        #: Needed to choose the first password, so that only whoever started the program can.
        self.setup_code: str | None = None if self.has_password else secrets.token_urlsafe(9)

    @property
    def has_password(self) -> bool:
        return self._path.is_file()

    def set_password(self, password: str) -> None:
        """Replaces the password and ends every session."""
        if not MIN_PASSWORD <= len(password) <= MAX_PASSWORD:
            raise PasswordRefused(f"{MIN_PASSWORD} to {MAX_PASSWORD} characters")
        salt = secrets.token_bytes(16)
        n, r, p = (_SCRYPT[k] for k in "nrp")
        record = {
            "kdf": "scrypt",
            "n": n,
            "r": r,
            "p": p,
            "salt": base64.b64encode(salt).decode(),
            "hash": base64.b64encode(_derive(password, salt, n, r, p)).decode(),
        }
        with self._lock:
            write_private(self._path, json.dumps(record) + "\n")
            self._sessions.clear()
            self.setup_code = None

    def first_password(self, code: str, password: str) -> bool:
        """False for a wrong code. The code works once."""
        with self._lock:
            self._refuse_while_waiting()
            expected = self.setup_code
            right = expected is not None and hmac.compare_digest(code.encode(), expected.encode())
            self._count(right)
        if right:
            self.set_password(password)
        return right

    def check(self, password: str) -> bool:
        """One guess at a time, and slower after several wrong ones."""
        with self._lock:
            self._refuse_while_waiting()
            if not self.has_password or len(password) > MAX_PASSWORD:
                return False
            record = json.loads(self._path.read_text(encoding="utf-8"))
            salt, expected = (base64.b64decode(record[k]) for k in ("salt", "hash"))
            found = _derive(password, salt, record["n"], record["r"], record["p"])
            right = hmac.compare_digest(found, expected)
            self._count(right)
            return right

    def _refuse_while_waiting(self) -> None:
        left = self._wait_until - self._clock()
        if left > 0:
            raise TooManyTries(left)

    def _count(self, right: bool) -> None:
        self._failed = 0 if right else self._failed + 1
        if self._failed >= FREE_TRIES:
            wait = min(LONGEST_WAIT_S, 2 ** (self._failed - FREE_TRIES + 1))
            self._wait_until = self._clock() + wait

    # -- sessions -------------------------------------------------------------

    def start(self) -> tuple[str, LoginSession]:
        """A new session: the value for the cookie, and what belongs to it."""
        token, now = secrets.token_urlsafe(32), self._clock()
        session = LoginSession(csrf=secrets.token_urlsafe(32), created=now, seen=now)
        with self._lock:
            while len(self._sessions) >= _MAX_SESSIONS:
                self._sessions.pop(min(self._sessions, key=lambda k: self._sessions[k].seen))
            self._sessions[_digest(token)] = session
        return token, session

    def session(self, cookies: str | None) -> LoginSession | None:
        token = _token(cookies)
        if token is None:
            return None
        now = self._clock()
        with self._lock:
            found = self._sessions.get(_digest(token))
            if found is None:
                return None
            if now - found.seen > IDLE_S or now - found.created > LONGEST_S:
                del self._sessions[_digest(token)]
                return None
            found.seen = now
            return found

    def end(self, cookies: str | None) -> None:
        token = _token(cookies)
        if token is not None:
            with self._lock:
                self._sessions.pop(_digest(token), None)


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _token(cookies: str | None) -> str | None:
    try:
        found = SimpleCookie(cookies or "").get(COOKIE)
    except CookieError:
        return None
    return found.value if found else None


def cookie(token: str, *, secure: bool) -> str:
    """HttpOnly: no script can read it. Strict: no other site can make the browser send it."""
    ends = "; Max-Age=0" if not token else ""
    return (
        f"{COOKIE}={token}; Path=/; HttpOnly; SameSite=Strict{'; Secure' if secure else ''}{ends}"
    )
