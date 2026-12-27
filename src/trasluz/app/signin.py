"""Signing in with ChatGPT from the settings page: the one attempt that is under way.

OpenAI sends the browser back to 127.0.0.1, which is the computer the browser runs on.

- If that is this machine, the attempt listens there and finishes by itself; the page asks how it
  went.
- If not, nothing listens there and the browser shows an error. The answer is in the address of
  that page, and the person carries it over. OpenAI's pages do not describe this (docs/agent.md).

Which of the two it is can be judged wrongly, for example behind an SSH tunnel. So an address that is
carried over is taken in both cases.

An attempt is in memory only, belongs to one login session, waits ten minutes and works once. What
the browser brings back holds a code that can be exchanged for tokens: it is in no log, no answer and
no error.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .settings import SettingsRefused

#: What this machine remembers of the account, so that OpenAI knows it again. No token.
MEMORY_FILE = "chatgpt-account-known.json"
PATIENCE_S = 600.0
#: Shown in the window of the sign-in, which knows nothing of the language of the application.
GOODBYE = (
    "You can close this page and go back to the application.<p lang=es>"
    "Puede cerrar esta página y volver a la aplicación."
)
#: Reasons of ``trasluz.agent.SignInRefused``, and the codes for which the page has words.
CODES = {
    "declined": "sign_in_declined",
    "failed": "sign_in_failed",
    "callback_not_valid": "sign_in_not_valid",
    "identity_not_valid": "sign_in_not_valid",
    "answer_not_valid": "sign_in_not_valid",
    "code_not_accepted": "sign_in_code_refused",
    "other_client": "sign_in_other_account",
    "other_account": "sign_in_other_account",
}


@dataclass(eq=False)
class _Run:
    owner: str
    ends: float
    #: None once it is over, and its secrets with it.
    attempt: Any | None
    state: str = "waiting"  # finishing, done, failed
    error: str | None = None


class SignIns:
    """At most one attempt; a new one takes the place of the one before."""

    def __init__(
        self,
        agent: Any | None,
        folder: Path,
        keep: Callable[[Any], None],
        audit: Callable[..., None],
        clock: Callable[[], float] = time.monotonic,
    ):
        """``keep`` stores the account and says so to whoever has to know."""
        self._agent = agent
        self._memory = folder / MEMORY_FILE
        self._keep, self._audit, self._clock = keep, audit, clock
        self._lock = threading.Lock()
        self._now: _Run | None = None

    def known(self) -> str | None:
        """The address of the account that signed in here last, or None."""
        if self._agent is None:
            return None
        return self._agent.chatgpt_signin.remembered(self._memory).get("email")

    def start(self, owner: str, host_id: str, *, here: bool, new_account: bool) -> str:
        """The address of OpenAI's page for a new attempt. ``owner`` names the login session."""
        parts = self._agent.chatgpt_signin
        attempt = parts.Attempt(self._memory, host_id=host_id, new_account=new_account)
        listener = None
        if here:
            with suppress(OSError):  # then the person carries the address over
                listener = parts.Listener(attempt.state, GOODBYE)
        address = attempt.address(listener.redirect_uri if listener else parts.UNHEARD)
        run = _Run(owner, self._clock() + PATIENCE_S, attempt)
        with self._lock:
            self._now = run
        if listener:
            threading.Thread(target=self._listen, args=(run, listener), daemon=True).start()
        return address

    def state(self, owner: str) -> dict[str, Any]:
        """``none``, ``waiting``, ``done`` or ``failed``, and then the code of the reason."""
        with self._lock:
            run = self._now
            if run is None or run.owner != owner:
                return {"state": "none", "error": None}
            self._look_at_the_clock(run)
            state = "waiting" if run.state == "finishing" else run.state
            return {"state": state, "error": run.error}

    def finish(self, owner: str, address: str) -> None:
        """Takes the address that the browser came back to. Raises :class:`SettingsRefused`."""
        with self._lock:
            run = self._now
            attempt = run.attempt if run and run.owner == owner else None
        if attempt is None:
            raise SettingsRefused("sign_in_over")
        try:
            answer = attempt.answer_in(address)
        except self._agent.SignInRefused:  # a slip of the hand: the attempt goes on waiting
            raise SettingsRefused("sign_in_address_wrong") from None
        self._finish(run, answer)

    def stop(self, owner: str | None = None) -> None:
        """Gives up the attempt, or only that of one login session."""
        with self._lock:
            if self._now and owner in (None, self._now.owner):
                self._now = None

    def _look_at_the_clock(self, run: _Run) -> None:
        if run.state == "waiting" and self._clock() > run.ends:
            run.state, run.error, run.attempt = "failed", "sign_in_over", None

    def _listen(self, run: _Run, listener: Any) -> None:
        with listener:
            try:
                answer = listener.wait(
                    PATIENCE_S, lambda: run is not self._now or run.state != "waiting"
                )
            except self._agent.SignInRefused:
                return
        with suppress(SettingsRefused):  # the page asks for it
            self._finish(run, answer)

    def _finish(self, run: _Run, answer: dict[str, str]) -> None:
        with self._lock:
            self._look_at_the_clock(run)
            if run is not self._now or run.state != "waiting":
                raise SettingsRefused("sign_in_over")
            run.state, attempt = "finishing", run.attempt
            run.attempt = None
        found = error = None
        try:
            found = attempt.finish(answer)
            with self._lock:  # the person may have signed out or logged out in the meantime
                if run is self._now:
                    self._keep(found)
                    run.state = "done"
                    return
            error = "sign_in_over"
        except self._agent.SignInRefused as refused:
            error = CODES.get(refused.code, "sign_in_failed")
        except self._agent.ProviderError:
            error = "sign_in_no_answer"
        except Exception:  # noqa: BLE001 - its text may quote what was received
            error = "sign_in_not_kept"
        run.error, run.state = error, "failed"
        self._audit("chatgpt_sign_in_failed", error=error)
        if found is not None:
            self._agent.chatgpt_account.revoke(found)
        raise SettingsRefused(error)
