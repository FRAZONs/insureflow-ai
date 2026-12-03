"""AI agent configuration (all values from environment variables)."""

from __future__ import annotations

import os
from collections.abc import Mapping
from typing import Any

from insureflow_common.config import base_config

SERVICE_NAME = "ai-agent"

EXTRA: dict[str, Any] = {
    "GATEWAY_URL": "http://api-gateway",
    # LLM (ADR-20): "demo" (offline, deterministic) or "azure_foundry" (gpt-5-nano deployed in Azure AI Foundry).
    "LLM_PROVIDER": "demo",
    "AZURE_FOUNDRY_ENDPOINT": "",  # https://<resource>.services.ai.azure.com
    "AZURE_FOUNDRY_API_KEY": "",
    "AZURE_FOUNDRY_CHAT_DEPLOYMENT": "",  # e.g. gpt-5-nano
    "AGENT_RATE_PER_MIN": 20,
    "AGENT_RATE_PER_DAY": 200,
    "AGENT_CONFIRM_TTL_SECONDS": 300,
    "AGENT_MAX_TOOL_STEPS": 6,
    "AGENT_CONVERSATION_TOKEN_BUDGET": 6000,
    "EXECUTOR_RETRY_BACKOFF": 0.2,
    # Knowledge retrieval (RAG). "none" = lexical (Postgres full-text) retrieval only;
    # "azure_foundry" = semantic, using an embedding deployment in the same Foundry resource.
    "RAG_EMBEDDING_PROVIDER": "none",
    "AZURE_FOUNDRY_EMBEDDING_DEPLOYMENT": "",  # e.g. text-embedding-3-small
    "RAG_TOP_K": 4,
    "RAG_MIN_SIMILARITY": 0.35,
    "RAG_MAX_CANDIDATES": 5000,
    "RAG_CHUNK_CHARS": 1200,
    "RAG_CHUNK_OVERLAP_CHARS": 150,
    # AI claim review (FR-AI-13, ADR-22). Only ai-agent-worker uses these, with its own service identity.
    "CLAIMS_SERVICE_URL": "http://claims-service:5005",
    "CLAIM_REVIEW_DEBOUNCE_SECONDS": 30,
    "CLAIM_REVIEW_MAX_ATTEMPTS": 4,
    "CLAIM_REVIEW_POLL_SECONDS": 2.0,
    # AI KYC review (FR-AI-16, ADR-23): the same worker reads customer-service's KYC bundle and documents.
    "CUSTOMER_SERVICE_URL": "http://customer-service:5002",
    "KYC_REVIEW_DEBOUNCE_SECONDS": 20,
}


def load_config(overrides: Mapping[str, Any] | None = None) -> dict[str, Any]:
    cfg = base_config(SERVICE_NAME, title="InsureFlow AI Agent", extra=EXTRA, overrides=overrides)
    # Gateway read timeout defaults to 8 s for the assistant (connect 2 s).
    if "HTTP_READ_TIMEOUT" not in (overrides or {}) and not os.getenv("HTTP_READ_TIMEOUT"):
        cfg["HTTP_READ_TIMEOUT"] = 8.0
    return cfg
