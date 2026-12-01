"""Test helpers shared by every service's test suite."""

from __future__ import annotations

import os
from typing import Any

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from .auth import encode_token

TEST_ISSUER = "insureflow-identity"
TEST_AUDIENCE = "insureflow-api"


def generate_rsa_keypair() -> tuple[str, str]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_pem = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode()
    public_pem = (
        key.public_key()
        .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        .decode()
    )
    return private_pem, public_pem


# Generated once per test process; every service test suite verifies with TEST_PUBLIC_KEY.
TEST_PRIVATE_KEY, TEST_PUBLIC_KEY = generate_rsa_keypair()


def make_token(
    sub: str, role: str, *, ttl: int = 900, typ: str = "access", private_pem: str | None = None, **extra: Any
) -> str:
    token, _ = encode_token(
        private_pem or TEST_PRIVATE_KEY,
        sub=sub,
        role=role,
        issuer=TEST_ISSUER,
        audience=TEST_AUDIENCE,
        ttl_seconds=ttl,
        typ=typ,
        extra=extra or None,
    )
    return token


def auth_header(sub: str, role: str, **kwargs: Any) -> dict[str, str]:
    return {"Authorization": f"Bearer {make_token(sub, role, **kwargs)}"}


def database_url_for_tests(db_name: str) -> str:
    """URL for a per-service test DB on the local test Postgres (see TESTING.md)."""
    base = os.getenv("TEST_DATABASE_URL", "postgresql+psycopg://postgres:postgres@localhost:55432/postgres")
    return make_url(base).set(database=db_name).render_as_string(hide_password=False)


def ensure_database(url: str) -> None:
    """Create the database in ``url`` if it does not exist."""
    target = make_url(url)
    admin = create_engine(target.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        exists = conn.execute(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": target.database}).scalar()
        if not exists:
            conn.execute(text(f'CREATE DATABASE "{target.database}"'))
    admin.dispose()


def reset_database(db) -> None:
    """Drop and recreate the public schema so each session starts clean."""
    with db.engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))


def truncate_all(db) -> None:
    tables = [t.name for t in reversed(db.metadata.sorted_tables)]
    if tables:
        with db.engine.begin() as conn:
            conn.execute(text("TRUNCATE " + ", ".join(f'"{t}"' for t in tables) + " RESTART IDENTITY CASCADE"))


def base_test_config(service_db: str, **overrides: Any) -> dict[str, Any]:
    cfg = {
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": database_url_for_tests(service_db),
        "SQLALCHEMY_ENGINE_OPTIONS": {"pool_pre_ping": True},
        "JWT_PUBLIC_KEY": TEST_PUBLIC_KEY,
        "JWKS_URL": None,
        "JWT_ISSUER": TEST_ISSUER,
        "JWT_AUDIENCE": TEST_AUDIENCE,
        "LOG_LEVEL": "WARNING",
    }
    cfg.update(overrides)
    return cfg
