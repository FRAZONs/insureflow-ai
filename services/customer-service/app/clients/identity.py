"""Identity Service internal client (CONTRACTS.md §3: GET /internal/users/{id})."""

from __future__ import annotations

import uuid
from typing import Any

from flask import current_app

from insureflow_common.errors import DependencyUnavailable
from insureflow_common.http import ServiceClient, build_service_client

_EXTENSION_KEY = "customer_identity_client"


def _client() -> ServiceClient:
    client = current_app.extensions.get(_EXTENSION_KEY)
    if client is None:
        client = build_service_client(current_app, "identity service", "IDENTITY_SERVICE_URL")
        current_app.extensions[_EXTENSION_KEY] = client
    return client


def get_user(user_id: uuid.UUID) -> dict[str, Any] | None:
    """Return ``{id, email, full_name, phone, role, is_active}`` or None when the user does not exist."""
    response = _client().get(f"/internal/users/{user_id}")
    if response.status_code == 404:
        return None
    if response.status_code != 200:
        raise DependencyUnavailable("The identity service is temporarily unavailable.")
    return response.json()
