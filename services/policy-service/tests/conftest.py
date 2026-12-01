"""Shared fixtures. Integration tests need the test Postgres (see TESTING.md)."""

from __future__ import annotations

import pytest

from insureflow_common.testing import base_test_config

QUOTE_URL = "http://quote-service.test"
CUSTOMER_URL = "http://customer-service.test"


@pytest.fixture(scope="session")
def config():
    return base_test_config(
        "policy_test",
        QUOTE_SERVICE_URL=QUOTE_URL,
        CUSTOMER_SERVICE_URL=CUSTOMER_URL,
        AGENT_ASSIGNMENT_CACHE_SECONDS=60,
    )
