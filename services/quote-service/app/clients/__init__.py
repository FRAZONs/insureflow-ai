"""Typed wrappers around peers' /internal APIs (SERVICE token, ServiceClient)."""

from __future__ import annotations

from flask import current_app

from insureflow_common.http import ServiceClient, build_service_client

_CLIENTS_KEY = "quote_peer_clients"


def peer(name: str, label: str, url_config_key: str) -> ServiceClient:
    """One ServiceClient per peer per app, so the circuit breaker state is shared."""
    clients = current_app.extensions.setdefault(_CLIENTS_KEY, {})
    if name not in clients:
        clients[name] = build_service_client(current_app._get_current_object(), label, url_config_key)
    return clients[name]
