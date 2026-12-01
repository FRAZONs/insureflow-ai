"""Shared fixtures. Integration tests need the test Postgres (see TESTING.md)."""

from __future__ import annotations

import pytest

from insureflow_common.testing import TEST_PRIVATE_KEY, base_test_config


@pytest.fixture(scope="session")
def config():
    return base_test_config(
        "identity_test",
        JWT_PRIVATE_KEY=TEST_PRIVATE_KEY,
        SERVICE_CLIENTS="policy-service=test-secret-policy,claims-service=test-secret-claims",
        COOKIE_SECURE=False,
        LOGIN_MAX_ATTEMPTS=5,
        LOCKOUT_MINUTES=15,
    )
