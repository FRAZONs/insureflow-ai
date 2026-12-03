"""Provider interface. Messages use a neutral shape converted by each adapter:

* ``{"role": "user"|"assistant", "content": str, "cards"?: [...]}``
* ``{"role": "assistant", "content": str, "tool_calls": [{"id", "name", "args"}]}``
* ``{"role": "tool", "tool_call_id", "name", "content": "<tool_result untrusted=...>", "result": {...}}``
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


class ProviderError(Exception):
    """Any failure talking to the model; surfaced to the user as a PROVIDER_ERROR event."""


@dataclass
class ToolCall:
    id: str
    name: str
    args: dict[str, Any]


@dataclass
class ProviderResponse:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)


class Provider:
    name = "base"
    model: str | None = None

    def complete(
        self, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> ProviderResponse:  # pragma: no cover - interface
        raise NotImplementedError

    supports_documents = False

    def complete_json(self, system: str, parts: list[dict[str, Any]]) -> str:  # pragma: no cover - interface
        """One request with text and document parts; returns the model's JSON object as text (claim review).

        Parts: ``{"type": "text", "text": str}`` or ``{"type": "document", "name": str, "mime": str, "data": bytes}``.
        """
        raise NotImplementedError
