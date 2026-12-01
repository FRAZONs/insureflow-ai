"""Typed wrapper around policy-service ``GET /internal/policies/{id}`` (fail closed, ARCHITECTURE §4.1)."""

from __future__ import annotations

import logging
import uuid

from flask import current_app

from insureflow_common.errors import DependencyUnavailable
from insureflow_common.http import ServiceClient, build_service_client

from ..domain.eligibility import PolicySnapshot

log = logging.getLogger(__name__)

_EXTENSION_KEY = "claims_policy_client"


def _client() -> ServiceClient:
    # One client per app so the circuit breaker state is shared across requests.
    client = current_app.extensions.get(_EXTENSION_KEY)
    if client is None:
        client = build_service_client(current_app, "policy service", "POLICY_SERVICE_URL")
        current_app.extensions[_EXTENSION_KEY] = client
    return client


def get_policy(policy_id: uuid.UUID) -> PolicySnapshot | None:
    """Return the policy, ``None`` when it does not exist, or raise ``DependencyUnavailable`` (503)."""
    response = _client().get(f"/internal/policies/{policy_id}")
    if response.status_code == 404:
        return None
    if response.status_code != 200:
        # 401/403 etc. mean we cannot verify eligibility: fail closed.
        log.error("unexpected policy-service response", extra={"status": response.status_code})
        raise DependencyUnavailable("The policy service is temporarily unavailable.")
    try:
        return PolicySnapshot.from_payload(response.json())
    except (KeyError, TypeError, ValueError) as exc:
        log.error("malformed policy-service response")
        raise DependencyUnavailable("The policy service returned an invalid response.") from exc
