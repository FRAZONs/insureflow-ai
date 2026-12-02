"""AzureOpenAIProvider: chat completions with function tools. The ``openai`` SDK is imported lazily."""

from __future__ import annotations

import json
from typing import Any

from .base import Provider, ProviderError, ProviderResponse, ToolCall

API_VERSION = "2024-10-21"


def to_openai_messages(system: str, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = [{"role": "system", "content": system}]
    for m in messages:
        role = m["role"]
        if role == "tool":
            out.append({"role": "tool", "tool_call_id": m["tool_call_id"], "content": m["content"]})
        elif role == "assistant" and m.get("tool_calls"):
            out.append(
                {
                    "role": "assistant",
                    "content": m.get("content") or None,
                    "tool_calls": [
                        {
                            "id": c["id"],
                            "type": "function",
                            "function": {"name": c["name"], "arguments": json.dumps(c["args"])},
                        }
                        for c in m["tool_calls"]
                    ],
                }
            )
        elif m.get("content"):
            out.append({"role": role, "content": m["content"]})
    return out


class AzureOpenAIProvider(Provider):
    name = "azure_openai"

    def __init__(self, endpoint: str, api_key: str, deployment: str, *, model: str | None = None, client: Any = None):
        self.model = model or deployment
        self.deployment = deployment
        self._endpoint, self._api_key, self._client = endpoint, api_key, client

    def _get_client(self) -> Any:
        if self._client is None:
            from openai import AzureOpenAI  # lazy

            self._client = AzureOpenAI(
                azure_endpoint=self._endpoint,
                api_key=self._api_key,
                api_version=API_VERSION,
                timeout=30.0,
                max_retries=1,
            )
        return self._client

    def complete(self, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> ProviderResponse:
        try:
            resp = self._get_client().chat.completions.create(
                model=self.deployment,
                messages=to_openai_messages(system, messages),
                tools=[
                    {
                        "type": "function",
                        "function": {"name": t["name"], "description": t["description"], "parameters": t["parameters"]},
                    }
                    for t in tools
                ]
                or None,
            )
        except Exception as exc:
            raise ProviderError(type(exc).__name__) from exc
        msg = resp.choices[0].message
        calls = []
        for c in msg.tool_calls or []:
            try:
                args = json.loads(c.function.arguments or "{}")
            except ValueError:
                args = {"_unparseable": True}
            calls.append(ToolCall(id=c.id, name=c.function.name, args=args))
        return ProviderResponse(text=msg.content or "", tool_calls=calls)
