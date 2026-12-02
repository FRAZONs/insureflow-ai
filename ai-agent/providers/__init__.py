"""Provider selection. A live provider without its credentials falls back to demo mode (FR-AI-09)."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

from .base import Provider, ProviderError, ProviderResponse, ToolCall
from .demo import DemoProvider

log = logging.getLogger(__name__)

__all__ = ["DemoProvider", "Provider", "ProviderError", "ProviderResponse", "ToolCall", "get_provider"]


def get_provider(config: Mapping[str, Any]) -> tuple[Provider, str]:
    """Return ``(provider, mode)`` where mode is ``"live"`` or ``"demo"``."""
    choice = (config.get("LLM_PROVIDER") or "demo").strip().lower().replace("-", "_")
    endpoint = config.get("AZURE_FOUNDRY_ENDPOINT")
    key = config.get("AZURE_FOUNDRY_API_KEY")
    deployment = config.get("AZURE_FOUNDRY_CHAT_DEPLOYMENT")
    if choice == "azure_foundry" and endpoint and key and deployment:
        from .azure_foundry import AzureFoundryProvider

        return AzureFoundryProvider(endpoint, key, deployment), "live"
    if choice not in {"demo", "azure_foundry"}:
        log.warning("unknown LLM_PROVIDER; running the demo assistant", extra={"provider": choice[:32]})
    elif choice == "azure_foundry":
        log.warning("LLM_PROVIDER=azure_foundry but endpoint, key or deployment is missing; running the demo assistant")
    return DemoProvider(), "demo"
