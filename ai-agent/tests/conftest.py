"""Shared fixtures. Integration tests need the test Postgres (see TESTING.md)."""

from __future__ import annotations

import pytest

from insureflow_common.testing import base_test_config


@pytest.fixture(scope="session")
def config():
    return base_test_config(
        "agent_test",
        GATEWAY_URL="http://gateway.test",
        LLM_PROVIDER="demo",
        EXECUTOR_RETRY_BACKOFF=0,
        AGENT_RATE_PER_MIN=20,
        AGENT_RATE_PER_DAY=200,
        AGENT_CONFIRM_TTL_SECONDS=300,
        AGENT_MAX_TOOL_STEPS=6,
        AGENT_CONVERSATION_TOKEN_BUDGET=6000,
        HTTP_CONNECT_TIMEOUT=2,
        HTTP_READ_TIMEOUT=8,
        ANTHROPIC_API_KEY="",
        AZURE_OPENAI_ENDPOINT="",
        AZURE_OPENAI_API_KEY="",
        AZURE_OPENAI_DEPLOYMENT="",
        LLM_MODEL="",
    )
