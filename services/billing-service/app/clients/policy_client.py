"""Policy Service client: ``GET /internal/policies/{id}`` (docs/CONTRACTS.md §3).

Fails closed: any transport error, 5xx or unexpected status becomes 503 (ARCHITECTURE §4.1),
because billing must never take money for an unknown amount.
"""

from __future__ import annotations

import logging
import uuid
from typing import Any

from flask import current_app

from insureflow_common.errors import DependencyUnavailable
from insureflow_common.http import ServiceClient, build_service_client

log = logging.getLogger(__name__)

_EXTENSION_KEY = "billing_policy_client"


def _client() -> ServiceClient:
    client = current_app.extensions.get(_EXTENSION_KEY)
    if client is None:
        client = build_service_client(current_app._get_current_object(), "policy service", "POLICY_SERVICE_URL")  # type: ignore[attr-defined]
        current_app.extensions[_EXTENSION_KEY] = client
    return client


def get_policy(policy_id: uuid.UUID) -> dict[str, Any] | None:
    """Return the internal policy view, or ``None`` when it does not exist."""
    response = _client().get(f"/internal/policies/{policy_id}")
    if response.status_code == 404:
        return None
    if response.status_code != 200:
        log.error("unexpected policy-service response", extra={"status": response.status_code})
        raise DependencyUnavailable("The policy service is temporarily unavailable.")
    try:
        body = response.json()
        premium = body["premium"]
        if not isinstance(premium.get("amount"), int) or isinstance(premium.get("amount"), bool):
            raise ValueError("premium amount must be an integer")
        return body
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        log.error("malformed policy-service response", extra={"error": str(exc)})
        raise DependencyUnavailable("The policy service returned an invalid response.") from exc
