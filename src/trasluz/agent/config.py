"""Which provider to talk to. Checked here once, so that no later error has to quote a value."""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

Kind = Literal[
    "anthropic", "openai", "openai_chatgpt_plan", "deepseek", "openai_compatible", "standin"
]

#: Names to offer, the default first. Read from the providers' pages on 2026-12-27 (docs/agent.md).
#: OpenAI has one entry because its larger models take tools only through another API.
DEFAULT_MODELS: dict[str, tuple[str, ...]] = {
    "anthropic": (
        "claude-opus-5-6",
        "claude-sonnet-5-6",
        "claude-haiku-5-5",
        "claude-fable-5-2",
    ),
    "openai": ("gpt-6-luna",),
    # What an account may use is in a list of its own (providers/responses.py: ``plan_models``).
    "openai_chatgpt_plan": ("gpt-6.3-astra", "gpt-6.2-sol", "gpt-6-luna"),
    "deepseek": ("deepseek-flash", "deepseek-v4-pro"),
    "openai_compatible": (),
    "standin": ("standin",),
}
BASE_URLS = {
    "anthropic": "https://api.anthropic.com",
    "openai": "https://api.openai.com/v1",
    "openai_chatgpt_plan": "https://api.openai.com/v1",
    "deepseek": "https://api.deepseek.com",
}
#: Models that take pictures in the form that is sent here, read from the providers' pages on
#: 2026-12-27 (docs/agent.md). Any other model of these is taken to be blind.
_SEEING = {
    "openai": ("gpt-6-luna",),
    "openai_chatgpt_plan": (
        "gpt-6.3-astra",
        "gpt-6.2-sol",
        "gpt-6.1-sol",
        "gpt-6.1-terra",
        "gpt-6-luna",
    ),
    "deepseek": ("deepseek-flash",),
}
_MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@+\[\]-]{0,119}")
#: What a server says about itself may be a path or an address. Neither is a model's name.
_NO_NAME = re.compile(r"://|\.\.|\.(?:local|lan|internal)\b|\d+\.\d+\.\d+\.\d+")
_KEY = re.compile(r"[\x21-\x7e]{8,1000}")
_LOCAL_SUFFIXES = (".localhost", ".local", ".lan", ".internal", ".home.arpa")


def model_name(value: object) -> str | None:
    """``value`` if it can be recorded as the name of a model."""
    if not isinstance(value, str) or not _MODEL.fullmatch(value) or _NO_NAME.search(value):
        return None
    return value


def _is_local(host: str) -> bool:
    """A machine of the person's own network, where plain HTTP is usual."""
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return "." not in host or host.endswith(_LOCAL_SUFFIXES)
    return (address.is_private or address.is_loopback) and not address.is_link_local


def _check_url(url: str) -> None:
    try:
        parts = urlsplit(url)
        host, _ = parts.hostname, parts.port
    except ValueError:
        raise ValueError("base_url is not a valid address") from None
    if parts.scheme not in ("http", "https") or not host or not re.fullmatch(r"[!-~]+", url):
        raise ValueError("base_url must start with https:// or http:// and name a host")
    if parts.username is not None or parts.password is not None or parts.query or parts.fragment:
        raise ValueError("base_url must not hold a password, a query or a fragment")
    if parts.scheme == "http" and not _is_local(host):
        raise ValueError("base_url must use https:// unless the server is in the local network")


@dataclass(frozen=True)
class ProviderConfig:
    """``ValueError`` for a setting that cannot work. No message repeats the key."""

    kind: Kind
    model: str
    api_key: str | None = field(default=None, repr=False)
    base_url: str | None = None
    exchange_dir: Path | None = None
    #: Where the sign-in with ChatGPT is kept (``chatgpt_account.AccountFile``), in place of a key.
    account_file: Path | None = None
    #: How long to wait for one answer. None: 300 s for a network provider, 900 s for a stand-in.
    timeout_s: float | None = None
    #: Whether the model can be shown a picture. None: by what is known of its name; a server of
    #: one's own is then taken to be blind.
    vision: bool | None = None

    def __post_init__(self) -> None:
        if self.kind not in DEFAULT_MODELS:
            raise ValueError("unknown kind of provider")
        if not isinstance(self.model, str) or not _MODEL.fullmatch(self.model):
            raise ValueError("the model name is empty or has characters that no model name has")
        if self.timeout_s is not None and not self.timeout_s > 0:
            raise ValueError("timeout_s must be positive")
        if self.kind == "standin":
            if self.exchange_dir is None:
                raise ValueError("a stand-in needs exchange_dir")
            if self.api_key or self.base_url:
                raise ValueError("a stand-in takes no api_key and no base_url")
            return
        if self.exchange_dir is not None:
            raise ValueError("exchange_dir is only for a stand-in")
        if self.kind == "openai_chatgpt_plan":
            if self.account_file is None:
                raise ValueError("a ChatGPT plan needs account_file")
            if self.api_key or self.base_url:  # its tokens go to OpenAI and nowhere else
                raise ValueError("a ChatGPT plan takes no api_key and no base_url")
            return
        if self.account_file is not None:
            raise ValueError("account_file is only for a ChatGPT plan")
        if self.api_key is None or self.api_key == "":
            if self.kind != "openai_compatible":
                raise ValueError("this provider needs an api_key")
        elif not isinstance(self.api_key, str) or not _KEY.fullmatch(self.api_key):
            # http.client would refuse it later, with the key in its message.
            raise ValueError("the api_key has a space, a line break or an unusual length")
        if self.base_url is None:
            if self.kind == "openai_compatible":
                raise ValueError("this provider needs a base_url")
        else:
            _check_url(self.base_url)

    @property
    def url(self) -> str:
        return (self.base_url or BASE_URLS[self.kind]).rstrip("/")

    @property
    def sees_pictures(self) -> bool:
        if self.vision is not None:
            return self.vision
        # Every current Claude model does, and whoever plays a stand-in finds the files.
        return self.kind in ("anthropic", "standin") or self.model in _SEEING.get(self.kind, ())

    @property
    def is_deepseek_hosted(self) -> bool:
        """Limited to public and synthetic data (docs/decisions.md, decision 6)."""
        if self.kind == "standin":
            return False
        host = urlsplit(self.url).hostname or ""
        return host == "deepseek.com" or host.endswith(".deepseek.com")
