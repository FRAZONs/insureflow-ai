"""customer-service ``/internal`` reads for the KYC review worker, with the ai-agent SERVICE token (ADR-23).

Only ``ai-agent-worker`` has ``SERVICE_CLIENT_SECRET``; the chat API process does not, so even a bug that called
this from a chat tool could not obtain a token. Tools never import this module (checked by a unit test).
"""

from __future__ import annotations

import logging
import uuid
from typing import Any

from flask import current_app

from insureflow_common.errors import DependencyUnavailable
from insureflow_common.http import ServiceClient, build_service_client

log = logging.getLogger(__name__)

_EXTENSION_KEY = "kyc_review_customers_client"


def _client() -> ServiceClient:
    client = current_app.extensions.get(_EXTENSION_KEY)
    if client is None:
        if not current_app.config.get("TESTING") and not current_app.config.get("SERVICE_CLIENT_SECRET"):
            raise RuntimeError("the KYC review worker needs SERVICE_CLIENT_SECRET (ai-agent service identity)")
        client = build_service_client(current_app, "customer service", "CUSTOMER_SERVICE_URL")
        current_app.extensions[_EXTENSION_KEY] = client
    return client


def get_bundle(customer_id: uuid.UUID) -> dict[str, Any] | None:
    """The KYC bundle, ``None`` when the customer does not exist; raises DependencyUnavailable otherwise."""
    response = _client().get(f"/internal/customers/{customer_id}/kyc-bundle")
    if response.status_code == 404:
        return None
    if response.status_code != 200:
        log.error("unexpected customer-service response", extra={"status": response.status_code})
        raise DependencyUnavailable("The customer service is temporarily unavailable.")
    return response.json()


def get_document(customer_id: uuid.UUID, document_id: str) -> bytes:
    response = _client().get(f"/internal/customers/{customer_id}/documents/{document_id}/content")
    if response.status_code != 200:
        log.error("KYC document read failed", extra={"status": response.status_code})
        raise DependencyUnavailable("A KYC document could not be read.")
    return response.content
