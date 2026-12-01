"""Identity Service configuration (all values from environment variables)."""

from __future__ import annotations

import os
from collections.abc import Mapping
from typing import Any

from insureflow_common.auth import load_pem, public_pem_from_private
from insureflow_common.config import base_config

SERVICE_NAME = "identity-service"

EXTRA: dict[str, Any] = {
    "JWT_PRIVATE_KEY": None,
    "JWT_ACCESS_TTL_SECONDS": 900,
    "JWT_REFRESH_TTL_SECONDS": 604800,
    "SERVICE_TOKEN_TTL_SECONDS": 300,
    "SERVICE_CLIENTS": "",
    "COOKIE_SECURE": True,
    "LOGIN_MAX_ATTEMPTS": 5,
    "LOCKOUT_MINUTES": 15,
    "BOOTSTRAP_ADMIN_EMAIL": None,
    "BOOTSTRAP_ADMIN_PASSWORD": None,
}


def load_config(overrides: Mapping[str, Any] | None = None) -> dict[str, Any]:
    overrides = dict(overrides or {})
    private_pem = load_pem(overrides.get("JWT_PRIVATE_KEY") or os.getenv("JWT_PRIVATE_KEY"))
    if private_pem:
        overrides["JWT_PRIVATE_KEY"] = private_pem
        # Identity verifies its own tokens with the matching public key (no JWKS round-trip).
        overrides.setdefault("JWT_PUBLIC_KEY", public_pem_from_private(private_pem))
        overrides.setdefault("JWKS_URL", None)
    return base_config(
        SERVICE_NAME,
        title="InsureFlow Identity Service",
        extra=EXTRA,
        required=("JWT_PRIVATE_KEY",),
        overrides=overrides,
    )


def parse_service_clients(raw: str) -> dict[str, str]:
    """Parse ``client_id=secret,client2=secret2``."""
    clients: dict[str, str] = {}
    for pair in (raw or "").split(","):
        if "=" in pair:
            client_id, secret = pair.split("=", 1)
            if client_id.strip() and secret.strip():
                clients[client_id.strip()] = secret.strip()
    return clients
