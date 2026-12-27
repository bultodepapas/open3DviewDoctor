"""How the installation is used, which language model the chat may use, and its key. The product
works without any.

The key is in ``settings.json`` (mode 0600) and nowhere else. No function here returns it to a
page: ``public`` says that there is one and its last four characters.
"""

from __future__ import annotations

import ipaddress
import json
import threading
from pathlib import Path
from typing import Any, Literal, get_args
from urllib.parse import urlsplit

from .files import read_json, write_private

Kind = Literal["anthropic", "openai", "deepseek", "openai_compatible", "standin"]
KINDS: tuple[str, ...] = get_args(Kind)
_HOSTS = {
    "anthropic": "api.anthropic.com",
    "openai": "api.openai.com",
    "deepseek": "api.deepseek.com",
    "standin": "this machine",
}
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
        self._lock = threading.Lock()
        kept = read_json(path) or {}
        self._provider: dict[str, Any] | None = kept.get("provider")
        self._mode: str | None = kept.get("mode") if kept.get("mode") in MODES else None

    @property
    def mode(self) -> str | None:
        """One of ``MODES``, or None as long as nobody has answered."""
        return self._mode

    def set_mode(self, mode: str) -> None:
        if mode not in MODES:
            raise ValueError(mode)
        with self._lock:
            self._save(self._provider, mode)

    @property
    def provider(self) -> dict[str, Any] | None:
        """``kind``, ``model``, ``base_url``, ``api_key``. For the code that calls the provider."""
        return dict(self._provider) if self._provider else None

    @property
    def recipient(self) -> str | None:
        """Who receives what the chat sends. A person's consent is tied to this."""
        p = self._provider
        if p is None:
            return None
        host = _HOSTS.get(p["kind"]) or urlsplit(p["base_url"]).netloc
        return f"{p['kind']} ({host})"

    @property
    def only_public_data(self) -> bool:
        """DeepSeek's hosted service gets public and synthetic data only (decision 6)."""
        p = self._provider or {}
        host = (urlsplit(p.get("base_url") or "").hostname or "").rstrip(".")
        named = host == "deepseek.com" or host.endswith(".deepseek.com")
        return p.get("kind") == "deepseek" or named

    def public(self) -> dict[str, Any] | None:
        p = self._provider
        if p is None:
            return None
        key = p.get("api_key")
        return {
            "kind": p["kind"],
            "model": p["model"],
            "base_url": p.get("base_url"),
            "recipient": self.recipient,
            "only_public_data": self.only_public_data,
            "key_set": bool(key),
            # Of a short key the last characters would be much of it.
            "key_ends": key[-4:] if key and len(key) >= 12 else None,
        }

    def change(
        self, kind: str, model: str, base_url: str | None = None, api_key: str | None = None
    ) -> None:
        """Keeps the stored key only while the same host receives it.

        Otherwise whoever holds a session could send the key to an address of their choice.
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
            old = self._provider or {}
            if api_key is None and (old.get("kind"), old.get("base_url")) == (kind, base_url):
                api_key = old.get("api_key")
            if kind == "standin":
                api_key = None
            elif api_key is None and kind != "openai_compatible":
                raise SettingsRefused("key_missing")  # a local server may need none
            self._save(
                {"kind": kind, "model": model, "base_url": base_url, "api_key": api_key},
                self._mode,
            )

    def forget(self) -> None:
        """No provider, and no key on disk."""
        with self._lock:
            self._save(None, self._mode)

    def _save(self, provider: dict[str, Any] | None, mode: str | None) -> None:
        kept = {"mode": mode, "provider": provider}
        write_private(self._path, json.dumps(kept, indent=1) + "\n")
        self._provider, self._mode = provider, mode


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
