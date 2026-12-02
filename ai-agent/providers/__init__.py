"""Provider selection. A live provider without its credentials falls back to demo mode (FR-AI-09)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .base import Provider, ProviderError, ProviderResponse, ToolCall
from .demo import DemoProvider

__all__ = ["DemoProvider", "Provider", "ProviderError", "ProviderResponse", "ToolCall", "get_provider"]


def get_provider(config: Mapping[str, Any]) -> tuple[Provider, str]:
    """Return ``(provider, mode)`` where mode is ``"live"`` or ``"demo"``."""
    choice = (config.get("LLM_PROVIDER") or "demo").strip().lower().replace("-", "_")
    model = config.get("LLM_MODEL") or None
    if choice == "anthropic" and config.get("ANTHROPIC_API_KEY"):
        from .anthropic_provider import AnthropicProvider

        return AnthropicProvider(config["ANTHROPIC_API_KEY"], model), "live"
    if (
        choice == "azure_openai"
        and config.get("AZURE_OPENAI_ENDPOINT")
        and config.get("AZURE_OPENAI_API_KEY")
        and config.get("AZURE_OPENAI_DEPLOYMENT")
    ):
        from .azure_openai_provider import AzureOpenAIProvider

        return (
            AzureOpenAIProvider(
                config["AZURE_OPENAI_ENDPOINT"],
                config["AZURE_OPENAI_API_KEY"],
                config["AZURE_OPENAI_DEPLOYMENT"],
                model=model,
            ),
            "live",
        )
    return DemoProvider(), "demo"
