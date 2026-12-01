"""JWT (RS256) verification, access decorators and the deny-by-default route guard.

skill.md §10. Every route must declare access with exactly one of:
    @public, @require_roles(...), @require_auth, @require_service

Decorator placement: put the access decorator directly under ``@blp.route`` for
function views, or as the TOP decorator on MethodView methods, so authentication
runs before request-body validation.
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import wraps
from typing import Any

import jwt
from cryptography.hazmat.primitives import serialization
from flask import Flask, current_app, g, request

from . import HUMAN_ROLES, ROLE_SERVICE
from .errors import AppError, DependencyUnavailable, Forbidden, Unauthorized

log = logging.getLogger(__name__)

ALGORITHM = "RS256"
LEEWAY_SECONDS = 30

# Endpoints that are framework-provided and need no declaration.
_EXEMPT_ENDPOINT_PREFIXES = ("api-docs.", "static")


@dataclass(frozen=True)
class Principal:
    sub: str
    role: str
    token: str
    claims: dict[str, Any] = field(default_factory=dict)

    @property
    def is_service(self) -> bool:
        return self.role == ROLE_SERVICE


# --------------------------------------------------------------------------- key helpers


def load_pem(value: str | None) -> str | None:
    """Accept PEM from env with literal ``\\n`` sequences."""
    if not value:
        return None
    return value.replace("\\n", "\n").strip() + "\n"


def key_id(public_pem: str) -> str:
    public_key = serialization.load_pem_public_key(public_pem.encode())
    der = public_key.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    return hashlib.sha256(der).hexdigest()[:16]


def public_pem_from_private(private_pem: str) -> str:
    private_key = serialization.load_pem_private_key(private_pem.encode(), password=None)
    return (
        private_key.public_key()
        .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        .decode()
    )


def encode_token(
    private_pem: str,
    *,
    sub: str,
    role: str,
    issuer: str,
    audience: str,
    ttl_seconds: int,
    typ: str = "access",
    extra: dict[str, Any] | None = None,
) -> tuple[str, datetime]:
    now = datetime.now(UTC)
    exp = now + timedelta(seconds=ttl_seconds)
    claims = {
        "iss": issuer,
        "aud": audience,
        "sub": sub,
        "role": role,
        "typ": typ,
        "iat": now,
        "nbf": now,
        "exp": exp,
        "jti": str(uuid.uuid4()),
        **(extra or {}),
    }
    kid = key_id(public_pem_from_private(private_pem))
    token = jwt.encode(claims, private_pem, algorithm=ALGORITHM, headers={"kid": kid})
    return token, exp


# --------------------------------------------------------------------------- verification


def init_auth(app: Flask) -> None:
    public_pem = load_pem(app.config.get("JWT_PUBLIC_KEY"))
    jwks_url = app.config.get("JWKS_URL")
    if not public_pem and not jwks_url:
        raise RuntimeError("Either JWT_PUBLIC_KEY or JWKS_URL must be configured")
    app.extensions["insureflow_auth"] = {
        "public_pem": public_pem,
        "jwks_client": jwt.PyJWKClient(jwks_url, cache_keys=True, lifespan=600)
        if jwks_url and not public_pem
        else None,
    }


def _signing_key(token: str) -> Any:
    state = current_app.extensions["insureflow_auth"]
    if state["public_pem"]:
        return state["public_pem"]
    try:
        return state["jwks_client"].get_signing_key_from_jwt(token).key
    except jwt.PyJWKClientConnectionError as exc:
        raise DependencyUnavailable("Token verification keys are unavailable.") from exc
    except jwt.PyJWKClientError as exc:
        raise Unauthorized("Invalid token.", code="INVALID_TOKEN") from exc


def verify_token(token: str) -> dict[str, Any]:
    try:
        claims = jwt.decode(
            token,
            _signing_key(token),
            algorithms=[ALGORITHM],
            audience=current_app.config["JWT_AUDIENCE"],
            issuer=current_app.config["JWT_ISSUER"],
            leeway=LEEWAY_SECONDS,
            options={"require": ["exp", "iat", "nbf", "sub", "iss", "aud"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise Unauthorized("The access token has expired.", code="TOKEN_EXPIRED") from exc
    except jwt.InvalidTokenError as exc:
        raise Unauthorized("Invalid token.", code="INVALID_TOKEN") from exc
    if claims.get("typ") != "access":
        raise Unauthorized("Invalid token type.", code="INVALID_TOKEN")
    if not claims.get("role"):
        raise Unauthorized("Invalid token.", code="INVALID_TOKEN")
    return claims


def authenticate() -> Principal:
    if getattr(g, "principal", None) is not None:
        return g.principal
    header = request.headers.get("Authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise Unauthorized()
    claims = verify_token(token.strip())
    g.principal = Principal(sub=str(claims["sub"]), role=str(claims["role"]), token=token.strip(), claims=claims)
    return g.principal


def current_principal() -> Principal:
    principal = getattr(g, "principal", None)
    if principal is None:
        raise Unauthorized()
    return principal


# --------------------------------------------------------------------------- decorators


def _mark(fn: Callable, access: tuple) -> Callable:
    fn._access = access  # type: ignore[attr-defined]
    return fn


def public(fn: Callable) -> Callable:
    return _mark(fn, ("public",))


def require_roles(*roles: str) -> Callable[[Callable], Callable]:
    unknown = set(roles) - set(HUMAN_ROLES)
    if unknown:
        raise ValueError(f"require_roles only accepts human roles, got {unknown}")

    def decorator(fn: Callable) -> Callable:
        @wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            principal = authenticate()
            if principal.role not in roles:
                raise Forbidden()
            return fn(*args, **kwargs)

        return _mark(wrapper, ("roles", tuple(roles)))

    return decorator


def require_auth(fn: Callable) -> Callable:
    """Any authenticated human user (CLIENT, AGENT or ADMIN). SERVICE tokens are rejected."""
    wrapped = require_roles(*HUMAN_ROLES)(fn)
    return _mark(wrapped, ("roles", HUMAN_ROLES))


def require_service(fn: Callable) -> Callable:
    """Only SERVICE tokens, only on /internal/* paths (ADR-09)."""

    @wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        if not request.path.startswith("/internal/"):
            raise AppError("Service routes must live under /internal/.", code="MISCONFIGURED_ROUTE")
        principal = authenticate()
        if not principal.is_service:
            raise Forbidden()
        return fn(*args, **kwargs)

    return _mark(wrapper, ("service",))


# --------------------------------------------------------------------------- route guard


def _handler_for_request(app: Flask) -> Callable | None:
    view = app.view_functions.get(request.endpoint or "")
    if view is None:
        return None
    view_class = getattr(view, "view_class", None)
    if view_class is not None:
        return getattr(view_class, request.method.lower(), None)
    return view


def undeclared_routes(app: Flask) -> list[str]:
    """Static check used by tests: every non-exempt route must declare access."""
    missing = []
    for rule in app.url_map.iter_rules():
        if rule.endpoint.startswith(_EXEMPT_ENDPOINT_PREFIXES):
            continue
        view = app.view_functions[rule.endpoint]
        view_class = getattr(view, "view_class", None)
        methods = (rule.methods or set()) - {"HEAD", "OPTIONS"}
        for method in methods:
            handler = getattr(view_class, method.lower(), None) if view_class else view
            if handler is not None and not hasattr(handler, "_access"):
                missing.append(f"{method} {rule.rule}")
    return sorted(missing)


def install_access_guard(app: Flask) -> None:
    @app.before_request
    def _deny_undeclared() -> None:
        endpoint = request.endpoint
        if endpoint is None or endpoint.startswith(_EXEMPT_ENDPOINT_PREFIXES) or request.method == "OPTIONS":
            return
        handler = _handler_for_request(app)
        if handler is not None and not hasattr(handler, "_access"):
            log.error("route has no access declaration", extra={"endpoint": endpoint})
            raise AppError("Route access is not declared.", code="ROUTE_ACCESS_UNDECLARED")
