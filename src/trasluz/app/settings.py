"""How the installation is used, which language model the chat may use, and its key. The product
works without any.

Several models may be set up, so that the same study can be given to one after the other. One of
them is in use: the chat and the auditor ask that one.

The keys are in ``settings.json`` (mode 0600) and nowhere else. No function here returns one to a
page: ``public`` says that there is one and its last four characters. A ChatGPT plan has no key; its
tokens are in a file of their own beside this one, because they are replaced every hour.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import threading
from pathlib import Path
from typing import Any, Literal, get_args
from urllib.parse import urlsplit

from .files import read_json, write_private

Kind = Literal[
    "anthropic", "openai", "openai_chatgpt_plan", "deepseek", "openai_compatible", "standin"
]
KINDS: tuple[str, ...] = get_args(Kind)
_HOSTS = {
    "anthropic": "api.anthropic.com",
    "openai": "api.openai.com",
    "openai_chatgpt_plan": "api.openai.com",
    "deepseek": "api.deepseek.com",
    "standin": "this machine",
}
#: Kinds that need no key: another sign-in, or none.
_WITHOUT_KEY = ("openai_chatgpt_plan", "standin")
#: The sign-in with ChatGPT, beside the settings. ``trasluz.agent.AccountFile`` reads and writes it.
ACCOUNT_FILE = "chatgpt-account.json"
#: Where a person sees and limits what this application uses of their plan. OpenAI's guidelines ask
#: for a link to it wherever the plan is in use.
USAGE_PAGE = "https://chatgpt.com/settings/usage"
#: Who works with this installation. It changes what the pages put first and nothing about access.
MODES = ("patient", "professional")
_LOCAL_SUFFIXES = (".localhost", ".local", ".lan", ".internal", ".home.arpa")


class SettingsRefused(ValueError):
    """``code`` names the reason; the page has the words."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


class Settings:
    def __init__(self, path: Path):
        self._path = path
        self.account_file = path.with_name(ACCOUNT_FILE)
        self._lock = threading.Lock()
        kept = read_json(path) or {}
        self._provider: dict[str, Any] | None = kept.get("provider")
        #: The ones that are set up and not in use.
        self._others: list[dict[str, Any]] = kept.get("others") or []
        self._mode: str | None = kept.get("mode") if kept.get("mode") in MODES else None

    @property
    def mode(self) -> str | None:
        """One of ``MODES``, or None as long as nobody has answered."""
        return self._mode

    def set_mode(self, mode: str) -> None:
        if mode not in MODES:
            raise ValueError(mode)
        with self._lock:
            self._save([self._provider, *self._others], mode)

    @property
    def provider(self) -> dict[str, Any] | None:
        """``kind``, ``model``, ``base_url``, ``api_key``. For the code that calls the provider."""
        return dict(self._provider) if self._provider else None

    @property
    def recipient(self) -> str | None:
        """Who receives what the chat sends. A person's consent is tied to this."""
        p = self._provider
        return _recipient(p) if p else None

    @property
    def only_public_data(self) -> bool:
        return _only_public_data(self._provider or {})

    def public(self) -> dict[str, Any] | None:
        """The one in use, as a page may see it."""
        return _public(self._provider) if self._provider else None

    def all_public(self) -> list[dict[str, Any]]:
        """Every one that is set up, the one in use first."""
        return [_public(p) for p in [self._provider, *self._others] if p]

    def change(
        self, kind: str, model: str, base_url: str | None = None, api_key: str | None = None
    ) -> None:
        """Sets up a model and puts it in use; the ones before it stay set up.

        A stored key is used again only for the host it was given for. Otherwise whoever holds a
        session could send the key to an address of their choice.
        """
        if kind not in KINDS:
            raise SettingsRefused("unknown_provider")
        model = model.strip()
        if not model and kind == "standin":
            model = "standin"
        if not 0 < len(model) <= 200 or not model.isprintable():
            raise SettingsRefused("model_missing")
        base_url = _checked_url(base_url) if kind == "openai_compatible" else None
        api_key = (api_key or "").strip() or None
        if api_key and (len(api_key) > 1000 or not api_key.isascii() or not api_key.isprintable()):
            raise SettingsRefused("key_malformed")
        with self._lock:
            known = [p for p in [self._provider, *self._others] if p]
            here = [p for p in known if (p["kind"], p.get("base_url")) == (kind, base_url)]
            if api_key is None:
                api_key = next((p["api_key"] for p in here if p.get("api_key")), None)
            if kind in _WITHOUT_KEY:
                api_key = None
            elif api_key is None and kind != "openai_compatible":
                raise SettingsRefused("key_missing")  # a local server may need none
            for p in here:  # one host has one key: an old one does not stay behind
                p["api_key"] = api_key
            new = {"kind": kind, "model": model, "base_url": base_url, "api_key": api_key}
            self._save([new, *(p for p in known if _id(p) != _id(new))], self._mode)

    def use(self, provider_id: str) -> None:
        """Puts one that is set up in use."""
        with self._lock:
            known = [p for p in [self._provider, *self._others] if p]
            chosen = [p for p in known if _id(p) == provider_id]
            if not chosen:
                raise SettingsRefused("unknown_provider")
            self._save([*chosen, *(p for p in known if p is not chosen[0])], self._mode)

    def forget(self, provider_id: str | None = None) -> None:
        """One of them, or all: no provider, and no key on disk."""
        with self._lock:
            known = [p for p in [self._provider, *self._others] if p]
            left = [p for p in known if provider_id is not None and _id(p) != provider_id]
            in_use = bool(left) and left[0] is self._provider
            # The next one is not put in use by itself: somebody else would receive the texts.
            self._save(left if in_use else [None, *left], self._mode)

    def _save(self, providers: list[dict[str, Any] | None], mode: str | None) -> None:
        """The first one is in use, or none is if that place is empty."""
        provider, *others = providers or [None]
        kept = {"mode": mode, "provider": provider, "others": others}
        write_private(self._path, json.dumps(kept, indent=1) + "\n")
        self._provider, self._others, self._mode = provider, others, mode


def _recipient(p: dict[str, Any]) -> str:
    host = _HOSTS.get(p["kind"]) or urlsplit(p["base_url"]).netloc
    return f"{p['kind']} ({host})"


def _only_public_data(p: dict[str, Any]) -> bool:
    """DeepSeek's hosted service gets public and synthetic data only (decision 6)."""
    host = (urlsplit(p.get("base_url") or "").hostname or "").rstrip(".")
    named = host == "deepseek.com" or host.endswith(".deepseek.com")
    return p.get("kind") == "deepseek" or named


def _id(p: dict[str, Any]) -> str:
    """The same for the same model at the same address, whatever its key."""
    said = json.dumps([p["kind"], p.get("base_url"), p["model"]])
    return hashlib.sha256(said.encode()).hexdigest()[:12]


def _public(p: dict[str, Any]) -> dict[str, Any]:
    key = p.get("api_key")
    return {
        "id": _id(p),
        "kind": p["kind"],
        "model": p["model"],
        "base_url": p.get("base_url"),
        "recipient": _recipient(p),
        "only_public_data": _only_public_data(p),
        "usage_page": USAGE_PAGE if p["kind"] == "openai_chatgpt_plan" else None,
        "key_set": bool(key),
        # Of a short key the last characters would be much of it.
        "key_ends": key[-4:] if key and len(key) >= 12 else None,
    }


def _checked_url(text: str | None) -> str:
    """An https address, or plain http to this machine or a private network only."""
    text = (text or "").strip()
    try:
        parts = urlsplit(text)
        host = parts.hostname
        _ = parts.port  # raises for a port that is no number
    except ValueError:
        raise SettingsRefused("address_malformed") from None
    odd = parts.username or parts.password or parts.query or parts.fragment
    if parts.scheme not in ("http", "https") or not host or odd or len(text) > 500:
        raise SettingsRefused("address_malformed")
    if parts.scheme == "http" and not _near(host):
        raise SettingsRefused("address_not_encrypted")
    return text.rstrip("/")


def _near(host: str) -> bool:
    """A machine of the person's own network. The same rule as trasluz.agent.config."""
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return "." not in host or host.endswith(_LOCAL_SUFFIXES)
    return (address.is_private or address.is_loopback) and not address.is_link_local
