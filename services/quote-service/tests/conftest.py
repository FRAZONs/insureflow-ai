"""Shared fixtures. Integration tests need the test Postgres (see TESTING.md)."""

from __future__ import annotations

import pytest

from insureflow_common.testing import base_test_config

POLICY_URL = "http://policy-service.test:5003"
CUSTOMER_URL = "http://customer-service.test:5002"


@pytest.fixture(scope="session")
def config():
    return base_test_config(
        "quote_test",
        POLICY_SERVICE_URL=POLICY_URL,
        CUSTOMER_SERVICE_URL=CUSTOMER_URL,
        QUOTE_VALIDITY_DAYS=30,
        PRODUCT_CACHE_TTL_SECONDS=300,
    )
