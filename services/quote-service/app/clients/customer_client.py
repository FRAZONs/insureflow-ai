"""Customer Service client: profile summary used to prefill risk inputs (ARCHITECTURE §4.1)."""

from __future__ import annotations

import logging
from typing import Any

from insureflow_common.errors import DependencyUnavailable

from . import peer

log = logging.getLogger(__name__)


def get_summary(customer_id: str) -> dict[str, Any] | None:
    """Return the customer summary, or ``None`` when it cannot be obtained (caller degrades)."""
    client = peer("customer", "customer service", "CUSTOMER_SERVICE_URL")
    try:
        response = client.get(f"/internal/customers/{customer_id}/summary")
    except DependencyUnavailable:
        log.warning("customer-service unavailable; quoting with request inputs only")
        return None
    if response.status_code != 200:
        log.info("no customer summary", extra={"status": response.status_code})
        return None
    try:
        return response.json()
    except ValueError:
        return None
