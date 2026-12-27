"""What passes between the loop and a provider module, in no provider's own format.

A user turn holds text, and pictures that a tool made for this model. There is no field for a file or
a path. Whether a picture may hold pixels of a study is decided where it is made
(``trasluz.tools.looking``), and a provider that cannot see is never given one.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Protocol


class ProviderError(Exception):
    """A failure by reason (a key of ``events.REASONS``). Never carries the provider's words,
    which may repeat part of a key or of a message."""

    def __init__(self, reason: str, *, status: int | None = None, code: str | None = None):
        self.reason, self.status, self.code = reason, status, code
        super().__init__(reason)


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    #: JSON text as the model wrote it. The registry judges it.
    arguments: str


@dataclass(frozen=True)
class UserTurn:
    #: (id of the call, JSON text of the result), in the order of the calls.
    results: tuple[tuple[str, str], ...] = ()
    texts: tuple[str, ...] = ()
    #: (id of the call, PNG file), in the order of the calls.
    pictures: tuple[tuple[str, bytes], ...] = ()

    def pictures_of(self, call_id: str) -> list[bytes]:
        return [png for i, png in self.pictures if i == call_id]


@dataclass(frozen=True)
class AssistantTurn:
    """``native`` is what the provider sent, given back unchanged: it can hold signed parts."""

    native: Any


@dataclass(frozen=True)
class Request:
    system: str
    #: From ``anthropic_tools`` or ``openai_tools``, whichever ``tool_format`` asks for.
    tools: list[dict[str, Any]]
    turns: tuple[UserTurn | AssistantTurn, ...]


@dataclass(frozen=True)
class Reply:
    stop: Literal["answer", "tools", "cut_off"]
    text: str
    calls: tuple[ToolCall, ...]
    native: Any
    bytes_in: int = 0
    tokens: dict[str, int] = field(default_factory=dict)
    #: The model that the provider says has answered: a name can stand for another one tomorrow.
    model: str | None = None


class Provider(Protocol):
    """One provider. ``encode`` is separate so that the loop can inspect the very bytes that
    will leave before ``send`` lets them. A provider may also have ``close()``, called once the
    session is over."""

    tool_format: Literal["anthropic", "openai"]

    def encode(self, request: Request) -> bytes: ...

    def send(self, body: bytes) -> Reply:
        """Raises :class:`ProviderError` and nothing else."""
        ...
