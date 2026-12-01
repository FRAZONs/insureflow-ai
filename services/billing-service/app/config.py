"""Billing Service configuration (all values from environment variables)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from insureflow_common.config import base_config

SERVICE_NAME = "billing-service"
EVENTS_QUEUE = "billing-service.events"

EXTRA: dict[str, Any] = {
    "POLICY_SERVICE_URL": "http://policy-service:5003",
}


def load_config(overrides: Mapping[str, Any] | None = None) -> dict[str, Any]:
    return base_config(
        SERVICE_NAME,
        title="InsureFlow Billing Service",
        extra=EXTRA,
        overrides=overrides,
    )
