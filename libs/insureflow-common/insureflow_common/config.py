"""Environment-driven configuration with fail-fast validation (skill.md §9)."""

from __future__ import annotations

import os
from collections.abc import Iterable, Mapping
from typing import Any


def _float(name: str, default: float) -> float:
    return float(os.getenv(name, str(default)))


def base_config(
    service: str,
    *,
    title: str,
    extra: Mapping[str, Any] | None = None,
    required: Iterable[str] = (),
    overrides: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a Flask config dict from environment variables.

    ``extra`` maps additional config keys to defaults; each is read from the env var
    of the same name. ``required`` lists keys that must be non-empty unless TESTING.
    """
    app_env = os.getenv("APP_ENV", "development")
    cfg: dict[str, Any] = {
        "APP_ENV": app_env,
        "SERVICE_NAME": service,
        "LOG_LEVEL": os.getenv("LOG_LEVEL", "INFO"),
        "SQLALCHEMY_DATABASE_URI": os.getenv("DATABASE_URL"),
        "SQLALCHEMY_ENGINE_OPTIONS": {"pool_pre_ping": True, "pool_size": 5, "max_overflow": 5},
        "JWT_ISSUER": os.getenv("JWT_ISSUER", "insureflow-identity"),
        "JWT_AUDIENCE": os.getenv("JWT_AUDIENCE", "insureflow-api"),
        "JWKS_URL": os.getenv("JWKS_URL"),
        "JWT_PUBLIC_KEY": os.getenv("JWT_PUBLIC_KEY"),
        "IDENTITY_SERVICE_URL": os.getenv("IDENTITY_SERVICE_URL", "http://identity-service:5001"),
        "SERVICE_CLIENT_ID": service,
        "SERVICE_CLIENT_SECRET": os.getenv("SERVICE_CLIENT_SECRET"),
        "HTTP_CONNECT_TIMEOUT": _float("HTTP_CONNECT_TIMEOUT", 2),
        "HTTP_READ_TIMEOUT": _float("HTTP_READ_TIMEOUT", 5),
        "RABBITMQ_URL": os.getenv("RABBITMQ_URL"),
        "EVENT_EXCHANGE": os.getenv("EVENT_EXCHANGE", "insureflow.events"),
        # flask-smorest / OpenAPI
        "API_TITLE": title,
        "API_VERSION": "v1",
        "OPENAPI_VERSION": "3.0.3",
        "OPENAPI_URL_PREFIX": "/",
        "OPENAPI_JSON_PATH": "openapi.json",
        "OPENAPI_SWAGGER_UI_PATH": "/docs"
        if os.getenv("ENABLE_API_DOCS", "true" if app_env != "production" else "false") == "true"
        else None,
        "OPENAPI_SWAGGER_UI_URL": "https://cdn.jsdelivr.net/npm/swagger-ui-dist/",
        "API_SPEC_OPTIONS": {
            "components": {
                "securitySchemes": {"bearerAuth": {"type": "http", "scheme": "bearer", "bearerFormat": "JWT"}}
            },
            "security": [{"bearerAuth": []}],
        },
        "JSON_SORT_KEYS": False,
        "MAX_CONTENT_LENGTH": 6 * 1024 * 1024,
    }
    for key, default in (extra or {}).items():
        raw = os.getenv(key)
        if raw is None:
            cfg[key] = default
        elif isinstance(default, bool):
            cfg[key] = raw.lower() in {"1", "true", "yes"}
        elif isinstance(default, int):
            cfg[key] = int(raw)
        elif isinstance(default, float):
            cfg[key] = float(raw)
        else:
            cfg[key] = raw
    if overrides:
        cfg.update(overrides)

    if not cfg.get("TESTING"):
        must = ["SQLALCHEMY_DATABASE_URI", *required]
        missing = [k for k in must if not cfg.get(k)]
        if not (cfg.get("JWKS_URL") or cfg.get("JWT_PUBLIC_KEY")):
            missing.append("JWKS_URL or JWT_PUBLIC_KEY")
        backend = cfg.get("STORAGE_BACKEND")
        if backend not in (None, "local", "azure_blob"):
            raise RuntimeError(f"{service}: STORAGE_BACKEND must be 'local' or 'azure_blob'")
        if backend == "azure_blob" and not (
            cfg.get("AZURE_STORAGE_CONNECTION_STRING") or cfg.get("AZURE_STORAGE_ACCOUNT_URL")
        ):
            missing.append("AZURE_STORAGE_CONNECTION_STRING or AZURE_STORAGE_ACCOUNT_URL")
        if missing:
            raise RuntimeError(f"{service}: missing required configuration: {', '.join(missing)}")
    return cfg
