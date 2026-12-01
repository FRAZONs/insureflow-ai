"""Shared fixtures. Integration tests need the test Postgres (see TESTING.md)."""

from __future__ import annotations

import pytest

from insureflow_common.testing import base_test_config

IDENTITY_URL = "http://identity.test"


@pytest.fixture(scope="session")
def config(tmp_path_factory):
    return base_test_config(
        "customer_test",
        STORAGE_BACKEND="local",
        STORAGE_LOCAL_ROOT=str(tmp_path_factory.mktemp("uploads")),
        IDENTITY_SERVICE_URL=IDENTITY_URL,
    )
