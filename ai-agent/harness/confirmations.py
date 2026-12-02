"""Confirmation store: pending actions bound to an args hash, TTL, single use (FR-AI-04)."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import update

from app.extensions import db
from app.models import PendingAction
from insureflow_common.errors import AppError, Conflict, NotFound


def args_hash(args: dict[str, Any]) -> str:
    raw = json.dumps(args, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(raw.encode()).hexdigest()


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def is_expired(row: PendingAction, now: datetime | None = None) -> bool:
    return _aware(row.expires_at) <= (now or datetime.now(UTC))


class ActionExpired(AppError):
    status, code, message = 410, "ACTION_EXPIRED", "This confirmation has expired. Please ask again."


def create(
    user_id: str, conversation_id: uuid.UUID, tool: str, args: dict[str, Any], summary: str, ttl_seconds: int
) -> PendingAction:
    row = PendingAction(
        id=uuid.uuid4(),
        user_id=user_id,
        conversation_id=conversation_id,
        tool=tool,
        args=args,
        args_sha256=args_hash(args),
        summary=summary,
        status="PENDING",
        expires_at=datetime.now(UTC) + timedelta(seconds=ttl_seconds),
    )
    db.session.add(row)
    db.session.commit()
    return row


def get_owned(action_id: uuid.UUID, user_id: str) -> PendingAction:
    row = db.session.get(PendingAction, action_id)
    if row is None or row.user_id != user_id:
        raise NotFound("Action not found.")
    return row


def claim(action: PendingAction, new_status: str = "EXECUTED") -> PendingAction:
    """Atomically take the single use of a pending action. Raises 410 if expired, 409 if used or altered.

    On success the row is marked ``new_status`` with ``used_at`` set (so a concurrent replay loses).
    """
    if action.status != "PENDING":
        raise Conflict("This action was already used.", code="ACTION_ALREADY_USED")
    if is_expired(action):
        db.session.execute(
            update(PendingAction)
            .where(PendingAction.id == action.id, PendingAction.status == "PENDING")
            .values(status="EXPIRED")
        )
        db.session.commit()
        raise ActionExpired()
    if args_hash(action.args) != action.args_sha256:
        db.session.execute(
            update(PendingAction)
            .where(PendingAction.id == action.id, PendingAction.status == "PENDING")
            .values(status="FAILED", used_at=datetime.now(UTC))
        )
        db.session.commit()
        raise Conflict("The stored action does not match its confirmation.", code="ACTION_ARGS_MISMATCH")
    res = db.session.execute(
        update(PendingAction)
        .where(PendingAction.id == action.id, PendingAction.status == "PENDING")
        .values(status=new_status, used_at=datetime.now(UTC))
    )
    db.session.commit()
    if res.rowcount != 1:
        raise Conflict("This action was already used.", code="ACTION_ALREADY_USED")
    db.session.refresh(action)
    return action


def mark(action_id: uuid.UUID, status: str) -> None:
    db.session.execute(update(PendingAction).where(PendingAction.id == action_id).values(status=status))
    db.session.commit()
