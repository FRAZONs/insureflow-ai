"""Policy Service configuration (all values from environment variables)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from insureflow_common.config import base_config

SERVICE_NAME = "policy-service"

EXTRA: dict[str, Any] = {
    "QUOTE_SERVICE_URL": "http://quote-service:5004",
    "CUSTOMER_SERVICE_URL": "http://customer-service:5002",
    # Seconds an AGENT -> customer assignment lookup is cached (skill.md §10.4).
    "AGENT_ASSIGNMENT_CACHE_SECONDS": 60,
}


def load_config(overrides: Mapping[str, Any] | None = None) -> dict[str, Any]:
    return base_config(
        SERVICE_NAME,
        title="InsureFlow Policy Service",
        extra=EXTRA,
        overrides=overrides,
    )
