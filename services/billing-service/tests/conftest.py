"""Shared fixtures. Integration tests need the test Postgres (see TESTING.md)."""

from __future__ import annotations

import pytest

from insureflow_common.testing import base_test_config

POLICY_URL = "http://policy-service.test"


@pytest.fixture(scope="session")
def config():
    return base_test_config("billing_test", POLICY_SERVICE_URL=POLICY_URL)
