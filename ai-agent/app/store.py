"""Persistence helpers for conversations and messages (all queries are scoped to the owner)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select

from harness.sse import iso_z
from insureflow_common.errors import NotFound

from .extensions import db
from .models import Conversation, Message, PendingAction

TITLE_MAX = 60
# Audit outcomes written at confirm/reject time (not counted as additional model tool calls).
CONFIRM_PHASE_OUTCOMES = (
    "CONFIRMED_OK",
    "CONFIRMED_FAILED",
    "REJECTED",
    "EXPIRED",
    "REPLAY",
    "TAMPERED",
    "DENIED_CONFIRM",
)


def get_owned_conversation(conversation_id: uuid.UUID, user_id: str) -> Conversation:
    conv = db.session.get(Conversation, conversation_id)
    if conv is None or conv.user_id != user_id:
        raise NotFound("Conversation not found.")
    return conv


def make_title(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= TITLE_MAX else text[: TITLE_MAX - 1].rstrip() + "…"


def add_message(
    conv: Conversation,
    role: str,
    content: str,
    cards: list[dict[str, Any]] | None = None,
    disclaimer: str | None = None,
) -> Message:
    msg = Message(
        id=uuid.uuid4(),
        conversation_id=conv.id,
        user_id=conv.user_id,
        role=role,
        content=content,
        cards=cards or [],
        disclaimer=disclaimer,
    )
    db.session.add(msg)
    if role == "user" and not conv.title:
        conv.title = make_title(content)
    conv.updated_at = datetime.now(UTC)
    db.session.commit()
    return msg


def message_dict(msg: Message) -> dict[str, Any]:
    return {
        "id": str(msg.id),
        "role": msg.role,
        "content": msg.content,
        "cards": msg.cards or [],
        "created_at": iso_z(msg.created_at),
    }


def assistant_event_payload(msg: Message) -> dict[str, Any]:
    return {"id": str(msg.id), "content": msg.content, "cards": msg.cards or [], "disclaimer": msg.disclaimer}


def pending_for(conv: Conversation) -> list[PendingAction]:
    now = datetime.now(UTC)
    stmt = (
        select(PendingAction)
        .where(
            PendingAction.conversation_id == conv.id,
            PendingAction.user_id == conv.user_id,
            PendingAction.status == "PENDING",
            PendingAction.expires_at > now,
        )
        .order_by(PendingAction.created_at)
    )
    return list(db.session.execute(stmt).scalars())


def recent_user_message_times(user_id: str, since: datetime) -> list[datetime]:
    stmt = (
        select(Message.created_at)
        .where(Message.user_id == user_id, Message.role == "user", Message.created_at >= since)
        .order_by(Message.created_at)
    )
    return [t if t.tzinfo else t.replace(tzinfo=UTC) for t in db.session.execute(stmt).scalars()]


def retry_after_seconds(times: list[datetime], limit: int, window: timedelta, now: datetime) -> int:
    """Seconds until the oldest counted message leaves the window enough to free one slot."""
    idx = max(0, len(times) - limit)
    return max(1, int((times[idx] + window - now).total_seconds()) + 1)


def stats() -> dict[str, Any]:
    from .models import ToolAudit

    now = datetime.now(UTC)
    by_tool = dict(
        db.session.execute(
            select(ToolAudit.tool, func.count())
            .where(ToolAudit.outcome.notin_(CONFIRM_PHASE_OUTCOMES))
            .group_by(ToolAudit.tool)
        ).all()
    )
    by_status = dict(
        db.session.execute(select(PendingAction.status, func.count()).group_by(PendingAction.status)).all()
    )
    pending_expired = db.session.execute(
        select(func.count())
        .select_from(PendingAction)
        .where(PendingAction.status == "PENDING", PendingAction.expires_at <= now)
    ).scalar_one()
    return {
        "conversations_total": db.session.execute(select(func.count()).select_from(Conversation)).scalar_one(),
        "messages_total": db.session.execute(select(func.count()).select_from(Message)).scalar_one(),
        "tool_calls_total": sum(by_tool.values()),
        "tool_calls_by_tool": by_tool,
        "confirmations": {
            "requested": sum(by_status.values()),
            "confirmed": by_status.get("EXECUTED", 0) + by_status.get("FAILED", 0),
            "rejected": by_status.get("REJECTED", 0),
            "expired": by_status.get("EXPIRED", 0) + pending_expired,
        },
    }
