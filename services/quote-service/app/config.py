"""Quote Service configuration (all values from environment variables)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from insureflow_common.config import base_config

SERVICE_NAME = "quote-service"

EXTRA: dict[str, Any] = {
    "POLICY_SERVICE_URL": "http://policy-service:5003",
    "CUSTOMER_SERVICE_URL": "http://customer-service:5002",
    "QUOTE_VALIDITY_DAYS": 30,
    "PRODUCT_CACHE_TTL_SECONDS": 300,
}


def load_config(overrides: Mapping[str, Any] | None = None) -> dict[str, Any]:
    return base_config(
        SERVICE_NAME,
        title="InsureFlow Quote Service",
        extra=EXTRA,
        overrides=overrides,
    )
