"""Authentication use cases: register, login, refresh rotation, logout, service tokens."""

from __future__ import annotations

import hmac
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from flask import current_app
from sqlalchemy import select, update

from insureflow_common import ROLE_CLIENT, ROLE_SERVICE
from insureflow_common.auth import encode_token
from insureflow_common.errors import Conflict, Locked, Unauthorized, ValidationFailed
from insureflow_common.models import record_audit

from ..config import parse_service_clients
from ..domain.passwords import password_issues
from ..domain.tokens import hash_token, new_refresh_token
from ..extensions import db
from ..models import AuditLog, RefreshToken, User

_hasher = PasswordHasher()  # Argon2id with library defaults
# Pre-computed hash used to keep login timing similar for unknown emails.
_DUMMY_HASH = _hasher.hash("dummy-password-for-timing-1")


@dataclass
class IssuedTokens:
    user: User
    access_token: str
    expires_in: int
    refresh_token: str
    refresh_expires_at: datetime


def _now() -> datetime:
    return datetime.now(UTC)


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def ensure_password_policy(password: str, email: str | None) -> None:
    issues = password_issues(password, email)
    if issues:
        raise ValidationFailed(
            "The password does not meet the policy.",
            code="WEAK_PASSWORD",
            details=[{"field": "password", "issue": issue} for issue in issues],
        )


def get_user_by_email(email: str) -> User | None:
    return db.session.execute(select(User).where(User.email == email.strip().lower())).scalar_one_or_none()


def create_user(email: str, password: str, full_name: str, phone: str | None, role: str) -> User:
    email = email.strip().lower()
    ensure_password_policy(password, email)
    if get_user_by_email(email) is not None:
        raise Conflict("An account with this email already exists.", code="EMAIL_TAKEN")
    user = User(
        email=email,
        password_hash=hash_password(password),
        full_name=full_name.strip(),
        phone=phone,
        role=role,
        is_active=True,
    )
    db.session.add(user)
    db.session.flush()
    return user


def register(email: str, password: str, full_name: str, phone: str | None) -> User:
    """FR-ID-01/07: self-registration always creates a CLIENT."""
    user = create_user(email, password, full_name, phone, ROLE_CLIENT)
    record_audit(
        db.session, AuditLog, "USER_REGISTERED", "user", user.id, actor_id=str(user.id), actor_role=ROLE_CLIENT
    )
    db.session.commit()
    return user


def _issue_access(user: User) -> tuple[str, int]:
    ttl = current_app.config["JWT_ACCESS_TTL_SECONDS"]
    token, _ = encode_token(
        current_app.config["JWT_PRIVATE_KEY"],
        sub=str(user.id),
        role=user.role,
        issuer=current_app.config["JWT_ISSUER"],
        audience=current_app.config["JWT_AUDIENCE"],
        ttl_seconds=ttl,
    )
    return token, ttl


def _issue_refresh(user: User, family_id: uuid.UUID) -> tuple[RefreshToken, str]:
    raw = new_refresh_token()
    token = RefreshToken(
        user_id=user.id,
        family_id=family_id,
        token_hash=hash_token(raw),
        expires_at=_now() + timedelta(seconds=current_app.config["JWT_REFRESH_TTL_SECONDS"]),
    )
    db.session.add(token)
    db.session.flush()
    return token, raw


def login(email: str, password: str) -> IssuedTokens:
    """FR-ID-03/09: verify credentials with lockout; issue access + refresh tokens."""
    user = get_user_by_email(email)
    now = _now()
    if user is None:
        verify_password(_DUMMY_HASH, password)  # timing equalisation
        record_audit(
            db.session, AuditLog, "LOGIN_FAILED", "user", None, outcome="FAILURE", details={"reason": "unknown_email"}
        )
        db.session.commit()
        raise Unauthorized("Invalid email or password.", code="INVALID_CREDENTIALS")

    if user.locked_until and user.locked_until > now:
        record_audit(db.session, AuditLog, "LOGIN_BLOCKED", "user", user.id, outcome="FAILURE", actor_id=str(user.id))
        db.session.commit()
        raise Locked("Too many failed attempts. Try again later.")

    if not verify_password(user.password_hash, password):
        user.failed_login_count += 1
        if user.failed_login_count >= current_app.config["LOGIN_MAX_ATTEMPTS"]:
            user.locked_until = now + timedelta(minutes=current_app.config["LOCKOUT_MINUTES"])
            user.failed_login_count = 0
            record_audit(
                db.session, AuditLog, "ACCOUNT_LOCKED", "user", user.id, outcome="FAILURE", actor_id=str(user.id)
            )
        record_audit(db.session, AuditLog, "LOGIN_FAILED", "user", user.id, outcome="FAILURE", actor_id=str(user.id))
        db.session.commit()
        raise Unauthorized("Invalid email or password.", code="INVALID_CREDENTIALS")

    if not user.is_active:
        record_audit(
            db.session,
            AuditLog,
            "LOGIN_FAILED",
            "user",
            user.id,
            outcome="FAILURE",
            details={"reason": "inactive"},
            actor_id=str(user.id),
        )
        db.session.commit()
        raise Unauthorized("This account is disabled.", code="ACCOUNT_DISABLED")

    user.failed_login_count = 0
    user.locked_until = None
    user.last_login_at = now
    if _hasher.check_needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    access, ttl = _issue_access(user)
    refresh, raw = _issue_refresh(user, uuid.uuid4())
    record_audit(db.session, AuditLog, "LOGIN_SUCCEEDED", "user", user.id, actor_id=str(user.id), actor_role=user.role)
    db.session.commit()
    return IssuedTokens(user, access, ttl, raw, refresh.expires_at)


def _revoke_family(family_id: uuid.UUID) -> None:
    db.session.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=_now())
    )


def revoke_all_for_user(user_id: uuid.UUID) -> None:
    db.session.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=_now())
    )


def refresh(raw_token: str | None) -> IssuedTokens:
    """FR-ID-03/04: rotate the refresh token; reuse of a rotated token revokes the family."""
    if not raw_token:
        raise Unauthorized("A refresh token is required.", code="INVALID_REFRESH_TOKEN")
    token = db.session.execute(
        select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw_token))
    ).scalar_one_or_none()
    if token is None:
        raise Unauthorized("Invalid refresh token.", code="INVALID_REFRESH_TOKEN")
    now = _now()
    if token.revoked_at is not None:
        _revoke_family(token.family_id)
        record_audit(
            db.session,
            AuditLog,
            "REFRESH_TOKEN_REUSE_DETECTED",
            "user",
            token.user_id,
            outcome="FAILURE",
            actor_id=str(token.user_id),
        )
        db.session.commit()
        raise Unauthorized("This session is no longer valid. Please log in again.", code="TOKEN_REUSE_DETECTED")
    if token.expires_at <= now:
        raise Unauthorized("The session has expired. Please log in again.", code="REFRESH_TOKEN_EXPIRED")
    user = db.session.get(User, token.user_id)
    if user is None or not user.is_active:
        _revoke_family(token.family_id)
        db.session.commit()
        raise Unauthorized("This account is disabled.", code="ACCOUNT_DISABLED")

    new_token, raw = _issue_refresh(user, token.family_id)
    token.revoked_at = now
    token.replaced_by_id = new_token.id
    access, ttl = _issue_access(user)
    db.session.commit()
    return IssuedTokens(user, access, ttl, raw, new_token.expires_at)


def logout(user_id: str, raw_token: str | None) -> None:
    """FR-ID-05: revoke the presented refresh token's family."""
    if raw_token:
        token = db.session.execute(
            select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw_token))
        ).scalar_one_or_none()
        if token is not None and str(token.user_id) == user_id:
            _revoke_family(token.family_id)
    record_audit(db.session, AuditLog, "LOGOUT", "user", user_id)
    db.session.commit()


def change_password(user_id: str, current_password: str, new_password: str) -> None:
    user = db.session.get(User, uuid.UUID(user_id))
    if user is None or not verify_password(user.password_hash, current_password):
        raise Unauthorized("The current password is incorrect.", code="INVALID_CREDENTIALS")
    ensure_password_policy(new_password, user.email)
    user.password_hash = hash_password(new_password)
    revoke_all_for_user(user.id)
    record_audit(db.session, AuditLog, "PASSWORD_CHANGED", "user", user.id)
    db.session.commit()


def issue_service_token(client_id: str, client_secret: str) -> tuple[str, int]:
    """FR-ID-11: client-credentials grant for internal services."""
    clients = parse_service_clients(current_app.config.get("SERVICE_CLIENTS", ""))
    expected = clients.get(client_id)
    if expected is None or not hmac.compare_digest(expected.encode(), client_secret.encode()):
        record_audit(
            db.session,
            AuditLog,
            "SERVICE_TOKEN_DENIED",
            "service_client",
            client_id,
            outcome="FAILURE",
            actor_id=client_id,
            actor_role=ROLE_SERVICE,
        )
        db.session.commit()
        raise Unauthorized("Invalid client credentials.", code="INVALID_CLIENT")
    ttl = current_app.config["SERVICE_TOKEN_TTL_SECONDS"]
    token, _ = encode_token(
        current_app.config["JWT_PRIVATE_KEY"],
        sub=client_id,
        role=ROLE_SERVICE,
        issuer=current_app.config["JWT_ISSUER"],
        audience=current_app.config["JWT_AUDIENCE"],
        ttl_seconds=ttl,
    )
    return token, ttl
