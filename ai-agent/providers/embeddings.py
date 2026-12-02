"""Embedding adapters for knowledge retrieval. Optional: without one, retrieval is lexical (full-text).

Only Azure OpenAI is supported: it is already an approved provider (ADR-14). Anthropic has no
embeddings API, so an Anthropic chat deployment either adds an Azure OpenAI embedding deployment
or runs lexical retrieval. The ``openai`` SDK is imported lazily.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Mapping
from typing import Any

from .base import ProviderError

log = logging.getLogger(__name__)

BATCH_SIZE = 16
MAX_DIM = 8192


class Embedder:
    name = "base"
    model = ""  # stored with every vector so vectors from different models are never compared

    def embed(self, texts: list[str]) -> list[list[float]]:  # pragma: no cover - interface
        raise NotImplementedError


def check_vectors(vectors: Any, expected: int) -> list[list[float]]:
    """Validate a provider response: right count, one consistent dimension, finite numbers."""
    if not isinstance(vectors, list) or len(vectors) != expected:
        raise ProviderError("EmbeddingCountMismatch")
    dim = None
    out: list[list[float]] = []
    for vec in vectors:
        if not isinstance(vec, list | tuple) or not 0 < len(vec) <= MAX_DIM:
            raise ProviderError("EmbeddingShapeInvalid")
        if dim is None:
            dim = len(vec)
        elif len(vec) != dim:
            raise ProviderError("EmbeddingDimensionMismatch")
        floats = [float(x) for x in vec]
        if not all(math.isfinite(x) for x in floats):
            raise ProviderError("EmbeddingNotFinite")
        out.append(floats)
    return out


class AzureOpenAIEmbedder(Embedder):
    name = "azure_openai"

    def __init__(self, endpoint: str, api_key: str, deployment: str, *, client: Any = None):
        from .azure_openai_provider import API_VERSION

        self.deployment = deployment
        self.model = f"azure_openai:{deployment}"
        self._endpoint, self._api_key, self._client, self._api_version = endpoint, api_key, client, API_VERSION

    def _get_client(self) -> Any:
        if self._client is None:
            from openai import AzureOpenAI  # lazy

            self._client = AzureOpenAI(
                azure_endpoint=self._endpoint,
                api_key=self._api_key,
                api_version=self._api_version,
                timeout=30.0,
                max_retries=1,
            )
        return self._client

    def embed(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for start in range(0, len(texts), BATCH_SIZE):
            batch = texts[start : start + BATCH_SIZE]
            try:
                resp = self._get_client().embeddings.create(model=self.deployment, input=batch)
                vectors = [d.embedding for d in sorted(resp.data, key=lambda d: d.index)]
            except ProviderError:
                raise
            except Exception as exc:
                raise ProviderError(type(exc).__name__) from exc
            out.extend(check_vectors(vectors, len(batch)))
        if out and len({len(v) for v in out}) != 1:
            raise ProviderError("EmbeddingDimensionMismatch")
        return out


def get_embedder(config: Mapping[str, Any]) -> Embedder | None:
    """Return the configured embedder, or None for lexical-only retrieval (also when credentials are missing)."""
    choice = (config.get("RAG_EMBEDDING_PROVIDER") or "none").strip().lower().replace("-", "_")
    if choice in {"", "none"}:
        return None
    if choice == "azure_openai":
        endpoint = config.get("AZURE_OPENAI_ENDPOINT")
        key = config.get("AZURE_OPENAI_API_KEY")
        deployment = config.get("AZURE_OPENAI_EMBEDDING_DEPLOYMENT")
        if endpoint and key and deployment:
            return AzureOpenAIEmbedder(endpoint, key, deployment)
        log.warning("RAG_EMBEDDING_PROVIDER=azure_openai but credentials are incomplete; using lexical retrieval")
        return None
    log.warning("unknown RAG_EMBEDDING_PROVIDER; using lexical retrieval", extra={"provider": choice[:32]})
    return None
