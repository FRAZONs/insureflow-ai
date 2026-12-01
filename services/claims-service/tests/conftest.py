"""Shared fixtures. Integration tests need the test Postgres (see TESTING.md)."""

from __future__ import annotations

import pytest

from insureflow_common.testing import base_test_config

POLICY_URL = "http://policy-service.test:5003"


@pytest.fixture(scope="session")
def config(tmp_path_factory):
    return base_test_config(
        "claims_test",
        POLICY_SERVICE_URL=POLICY_URL,
        SERVICE_CLIENT_SECRET="test-secret-claims",
        STORAGE_BACKEND="local",
        STORAGE_LOCAL_ROOT=str(tmp_path_factory.mktemp("uploads")),
        MAX_DOCUMENTS_PER_CLAIM=10,
    )
