"""Azure AI Foundry adapter: chat completions with function tools (ADR-20).

The chat model is a GPT model deployed in Foundry (``gpt-5-nano`` by default; the deployment name is
configuration). Foundry serves it through the OpenAI-compatible ``/openai/v1`` route, so the standard ``openai``
SDK is used with no ``api-version``. The SDK is imported lazily: demo mode and tests need no vendor SDK.
"""

from __future__ import annotations

import base64
import json
from typing import Any
from urllib.parse import urlparse

from .base import Provider, ProviderError, ProviderResponse, ToolCall

V1_PATH = "/openai/v1"
TIMEOUT_SECONDS = 60.0  # reasoning models can take longer than classic chat models


def foundry_base_url(endpoint: str) -> str:
    """Normalise a Foundry resource endpoint to its ``/openai/v1/`` base URL.

    Accepts ``https://<resource>.services.ai.azure.com``, ``https://<resource>.openai.azure.com``,
    or either with ``/openai/v1`` already appended. Only HTTPS is allowed: the API key travels in a header.
    """
    url = (endpoint or "").strip().rstrip("/")
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.netloc:
        raise ValueError("AZURE_FOUNDRY_ENDPOINT must be an https:// URL")
    if not url.endswith(V1_PATH):
        url = url + V1_PATH
    return url + "/"


def make_client(endpoint: str, api_key: str) -> Any:
    from openai import OpenAI  # lazy

    return OpenAI(base_url=foundry_base_url(endpoint), api_key=api_key, timeout=TIMEOUT_SECONDS, max_retries=1)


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


def to_openai_parts(parts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Neutral review parts -> chat content parts. PDFs go as ``file`` parts, images as ``image_url`` data URIs."""
    out: list[dict[str, Any]] = []
    for part in parts:
        if part["type"] == "text":
            out.append({"type": "text", "text": part["text"]})
            continue
        data_uri = f"data:{part['mime']};base64,{base64.b64encode(part['data']).decode()}"
        if part["mime"] == "application/pdf":
            out.append({"type": "file", "file": {"filename": f"{part['name']}.pdf", "file_data": data_uri}})
        elif part["mime"].startswith("image/"):
            out.append({"type": "image_url", "image_url": {"url": data_uri}})
        else:
            raise ValueError(f"unsupported document type {part['mime']}")
    return out


class AzureFoundryProvider(Provider):
    name = "azure_foundry"
    supports_documents = True

    def __init__(self, endpoint: str, api_key: str, deployment: str, *, client: Any = None):
        foundry_base_url(endpoint)  # fail fast on a non-HTTPS endpoint
        self.model = deployment
        self.deployment = deployment
        self._endpoint, self._api_key, self._client = endpoint, api_key, client

    def _get_client(self) -> Any:
        if self._client is None:
            self._client = make_client(self._endpoint, self._api_key)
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
            msg = resp.choices[0].message
        except Exception as exc:
            raise ProviderError(type(exc).__name__) from exc
        calls = []
        for c in msg.tool_calls or []:
            try:
                args = json.loads(c.function.arguments or "{}")
            except ValueError:
                args = {"_unparseable": True}
            calls.append(ToolCall(id=c.id, name=c.function.name, args=args))
        # Reasoning models may return their chain of thought separately (``reasoning_content``); it is
        # deliberately ignored: only the final answer reaches the user and the output guard.
        return ProviderResponse(text=msg.content or "", tool_calls=calls)

    def complete_json(self, system: str, parts: list[dict[str, Any]]) -> str:
        try:
            resp = self._get_client().chat.completions.create(
                model=self.deployment,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": to_openai_parts(parts)}],
                response_format={"type": "json_object"},
            )
            return resp.choices[0].message.content or ""
        except Exception as exc:
            raise ProviderError(type(exc).__name__) from exc
