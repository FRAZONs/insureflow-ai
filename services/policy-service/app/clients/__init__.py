"""Typed wrappers around peer services' /internal APIs (docs/CONTRACTS.md §3).

Every transport failure, 5xx or open breaker surfaces as ``DependencyUnavailable`` (503).
Clients are cached per app so the circuit breaker state survives across requests.
"""

from __future__ import annotations

import logging
import time
import uuid
from typing import Any

from flask import current_app

from insureflow_common.errors import Conflict, DependencyUnavailable, NotFound
from insureflow_common.http import ServiceClient, build_service_client

log = logging.getLogger(__name__)

_EXT_KEY = "policy_service_clients"


def _client(name: str, url_key: str) -> ServiceClient:
    cache = current_app.extensions.setdefault(_EXT_KEY, {})
    if name not in cache:
        cache[name] = build_service_client(current_app, name, url_key)
    return cache[name]


def reset_clients() -> None:
    """Drop cached clients (and their breakers). Used by tests."""
    current_app.extensions.pop(_EXT_KEY, None)


def _unexpected(service: str, status: int) -> DependencyUnavailable:
    log.warning("unexpected peer response", extra={"dependency": service, "status": status})
    return DependencyUnavailable(f"The {service} is temporarily unavailable.")


# --------------------------------------------------------------------------- quote-service


def get_quote(quote_id: uuid.UUID) -> dict[str, Any] | None:
    """GET /internal/quotes/{id}. Returns None when the quote does not exist."""
    resp = _client("quote service", "QUOTE_SERVICE_URL").get(f"/internal/quotes/{quote_id}")
    if resp.status_code == 404:
        return None
    if resp.status_code != 200:
        raise _unexpected("quote service", resp.status_code)
    return resp.json()


def convert_quote(quote_id: uuid.UUID, policy_id: uuid.UUID) -> None:
    """POST /internal/quotes/{id}/convert (idempotent for the same policy_id)."""
    resp = _client("quote service", "QUOTE_SERVICE_URL").post(
        f"/internal/quotes/{quote_id}/convert", json={"policy_id": str(policy_id)}, idempotent=True
    )
    if resp.status_code == 200:
        return
    if resp.status_code == 404:
        raise NotFound("Quote not found.", code="QUOTE_NOT_FOUND")
    if resp.status_code == 409:
        raise Conflict("The quote can no longer be converted into a policy.", code="QUOTE_NOT_ACCEPTED")
    raise _unexpected("quote service", resp.status_code)


# --------------------------------------------------------------------------- customer-service

_assignment_cache: dict[str, tuple[float, str | None]] = {}


def get_customer_summary(customer_id: uuid.UUID | str) -> dict[str, Any] | None:
    """GET /internal/customers/{id}/summary. Returns None when there is no profile."""
    resp = _client("customer service", "CUSTOMER_SERVICE_URL").get(f"/internal/customers/{customer_id}/summary")
    if resp.status_code == 404:
        return None
    if resp.status_code != 200:
        raise _unexpected("customer service", resp.status_code)
    summary = resp.json()
    _assignment_cache[str(customer_id)] = (time.monotonic(), summary.get("assigned_agent_id"))
    return summary


def assigned_agent_id(customer_id: uuid.UUID | str) -> str | None:
    """Assigned agent for a customer, cached for AGENT_ASSIGNMENT_CACHE_SECONDS (skill.md §10.4)."""
    ttl = current_app.config.get("AGENT_ASSIGNMENT_CACHE_SECONDS", 60)
    cached = _assignment_cache.get(str(customer_id))
    if cached is not None and time.monotonic() - cached[0] < ttl:
        return cached[1]
    summary = get_customer_summary(customer_id)
    return summary.get("assigned_agent_id") if summary else None


def clear_assignment_cache() -> None:
    _assignment_cache.clear()
