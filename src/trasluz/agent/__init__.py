"""The agent loop: a language model, reached with the user's own key, operates the typed tools.

The pipeline needs none of this. Importing this package opens no connection and loads no provider;
only the modules in ``providers/`` can. See docs/agent.md.
"""

from .config import DEFAULT_MODELS, ProviderConfig
from .events import REASONS, Event
from .session import ChatSession, test_provider

__all__ = [
    "DEFAULT_MODELS",
    "REASONS",
    "ChatSession",
    "Event",
    "ProviderConfig",
    "test_provider",
]
