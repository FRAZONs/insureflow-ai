"""AI agent configuration (all values from environment variables)."""

from __future__ import annotations

import os
from collections.abc import Mapping
from typing import Any

from insureflow_common.config import base_config

SERVICE_NAME = "ai-agent"

EXTRA: dict[str, Any] = {
    "GATEWAY_URL": "http://api-gateway",
    "LLM_PROVIDER": "demo",
    "LLM_MODEL": "",
    "ANTHROPIC_API_KEY": "",
    "AZURE_OPENAI_ENDPOINT": "",
    "AZURE_OPENAI_API_KEY": "",
    "AZURE_OPENAI_DEPLOYMENT": "",
    "AGENT_RATE_PER_MIN": 20,
    "AGENT_RATE_PER_DAY": 200,
    "AGENT_CONFIRM_TTL_SECONDS": 300,
    "AGENT_MAX_TOOL_STEPS": 6,
    "AGENT_CONVERSATION_TOKEN_BUDGET": 6000,
    "EXECUTOR_RETRY_BACKOFF": 0.2,
    # Knowledge retrieval (RAG). "none" = lexical (Postgres full-text) retrieval only; "azure_openai" = semantic.
    "RAG_EMBEDDING_PROVIDER": "none",
    "AZURE_OPENAI_EMBEDDING_DEPLOYMENT": "",
    "RAG_TOP_K": 4,
    "RAG_MIN_SIMILARITY": 0.35,
    "RAG_MAX_CANDIDATES": 5000,
    "RAG_CHUNK_CHARS": 1200,
    "RAG_CHUNK_OVERLAP_CHARS": 150,
}


def load_config(overrides: Mapping[str, Any] | None = None) -> dict[str, Any]:
    cfg = base_config(SERVICE_NAME, title="InsureFlow AI Agent", extra=EXTRA, overrides=overrides)
    # Gateway read timeout defaults to 8 s for the assistant (connect 2 s).
    if "HTTP_READ_TIMEOUT" not in (overrides or {}) and not os.getenv("HTTP_READ_TIMEOUT"):
        cfg["HTTP_READ_TIMEOUT"] = 8.0
    return cfg
