"""The only modules of the package that open a network connection for a language model.

To add one: write a module with ``tool_format``, ``encode`` and ``send`` (``messages.Provider``),
give it a kind in ``config.py`` and a branch here. The loop stays as it is.
"""

from __future__ import annotations

from ..config import ProviderConfig
from ..messages import Provider


def make_provider(config: ProviderConfig) -> Provider:
    if config.kind == "anthropic":
        from .anthropic import AnthropicMessages

        return AnthropicMessages(config)
    if config.kind == "standin":
        from .standin import StandIn

        return StandIn(config)
    if config.kind == "openai_chatgpt_plan":
        from .responses import PlanResponses

        return PlanResponses(config)
    from .chat_completions import ChatCompletions

    return ChatCompletions(config)


def plan_models(config: ProviderConfig) -> list[dict[str, str]]:
    """``slug`` and ``display_name`` of the models that the signed-in ChatGPT account may use, in
    OpenAI's order. Asks OpenAI, with nothing about a study. Raises ``ProviderError`` only."""
    from .responses import list_models

    return list_models(config)
