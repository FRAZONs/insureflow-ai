"""AnthropicProvider: Messages API with tool use. The ``anthropic`` SDK is imported lazily."""

from __future__ import annotations

from typing import Any

from .base import Provider, ProviderError, ProviderResponse, ToolCall

DEFAULT_MODEL = "claude-sonnet-4-5"


def to_anthropic_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for m in messages:
        role = m["role"]
        if role == "tool":
            block = {"type": "tool_result", "tool_use_id": m["tool_call_id"], "content": m["content"]}
            if out and out[-1]["role"] == "user" and isinstance(out[-1]["content"], list):
                out[-1]["content"].append(block)
            else:
                out.append({"role": "user", "content": [block]})
        elif role == "assistant" and m.get("tool_calls"):
            blocks: list[dict[str, Any]] = []
            if m.get("content"):
                blocks.append({"type": "text", "text": m["content"]})
            blocks += [
                {"type": "tool_use", "id": c["id"], "name": c["name"], "input": c["args"]} for c in m["tool_calls"]
            ]
            out.append({"role": "assistant", "content": blocks})
        elif m.get("content"):
            out.append({"role": role, "content": m["content"]})
    return out


class AnthropicProvider(Provider):
    name = "anthropic"

    def __init__(self, api_key: str, model: str | None = None, *, client: Any = None, max_tokens: int = 1024):
        self.model = model or DEFAULT_MODEL
        self.max_tokens = max_tokens
        self._api_key = api_key
        self._client = client

    def _get_client(self) -> Any:
        if self._client is None:
            import anthropic  # lazy: demo mode and tests need no vendor SDK

            self._client = anthropic.Anthropic(api_key=self._api_key, timeout=30.0, max_retries=1)
        return self._client

    def complete(self, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> ProviderResponse:
        try:
            resp = self._get_client().messages.create(
                model=self.model,
                max_tokens=self.max_tokens,
                system=system,
                messages=to_anthropic_messages(messages),
                tools=[
                    {"name": t["name"], "description": t["description"], "input_schema": t["parameters"]} for t in tools
                ],
            )
        except Exception as exc:
            raise ProviderError(type(exc).__name__) from exc
        text, calls = [], []
        for block in resp.content:
            if block.type == "text":
                text.append(block.text)
            elif block.type == "tool_use":
                calls.append(ToolCall(id=block.id, name=block.name, args=dict(block.input or {})))
        return ProviderResponse(text="".join(text), tool_calls=calls)
