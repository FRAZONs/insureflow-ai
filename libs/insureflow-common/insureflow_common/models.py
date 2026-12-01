"""Model factories for tables every service shares by convention (not by database).

Each service calls these with its own Flask-SQLAlchemy ``db`` so the tables live in
that service's own database (ARCHITECTURE.md §7).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from flask import g, has_request_context
from sqlalchemy import DateTime, String, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column


def utcnow() -> datetime:
    return datetime.now(UTC)


def make_audit_model(db):
    class AuditLog(db.Model):
        """Append-only audit trail (FR-ADM-02, NFR-17)."""

        __tablename__ = "audit_log"

        id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
        occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
        actor_id: Mapped[str | None] = mapped_column(String(64))
        actor_role: Mapped[str | None] = mapped_column(String(16))
        action: Mapped[str] = mapped_column(String(64), index=True)
        resource_type: Mapped[str] = mapped_column(String(32))
        resource_id: Mapped[str | None] = mapped_column(String(64))
        outcome: Mapped[str] = mapped_column(String(16), default="SUCCESS")
        request_id: Mapped[str | None] = mapped_column(String(64))
        details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)

        def to_dict(self) -> dict[str, Any]:
            return {
                "id": str(self.id),
                "occurred_at": self.occurred_at,
                "actor_id": self.actor_id,
                "actor_role": self.actor_role,
                "action": self.action,
                "resource_type": self.resource_type,
                "resource_id": self.resource_id,
                "outcome": self.outcome,
                "request_id": self.request_id,
                "details": self.details,
            }

    return AuditLog


def record_audit(
    session,
    audit_model,
    action: str,
    resource_type: str,
    resource_id: Any = None,
    *,
    outcome: str = "SUCCESS",
    details: dict[str, Any] | None = None,
    actor_id: str | None = None,
    actor_role: str | None = None,
) -> None:
    """Add an audit row to the current session (committed with the business change)."""
    from .log import redact

    principal = getattr(g, "principal", None) if has_request_context() else None
    session.add(
        audit_model(
            actor_id=actor_id or (principal.sub if principal else None),
            actor_role=actor_role or (principal.role if principal else None),
            action=action,
            resource_type=resource_type,
            resource_id=str(resource_id) if resource_id is not None else None,
            outcome=outcome,
            request_id=getattr(g, "request_id", None) if has_request_context() else None,
            details=redact(details or {}),
        )
    )


def make_event_models(db):
    """Outbox + processed-event tables (ADR-08)."""

    class OutboxEvent(db.Model):
        __tablename__ = "outbox_events"

        id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
        event_type: Mapped[str] = mapped_column(String(64), index=True)
        envelope: Mapped[dict[str, Any]] = mapped_column(JSONB)
        created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
        published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)

    class ProcessedEvent(db.Model):
        __tablename__ = "processed_events"

        event_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
        event_type: Mapped[str] = mapped_column(String(64))
        processed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    return OutboxEvent, ProcessedEvent
