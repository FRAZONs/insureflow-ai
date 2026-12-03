"""Claims Service persistence models (claims_db only)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import BigInteger, Date, DateTime, ForeignKey, Integer, Sequence, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from insureflow_common.models import make_audit_model, make_event_models, utcnow

from ..extensions import db

CLAIM_NUMBER_SEQ = Sequence("claim_number_seq", metadata=db.metadata)


def money(amount: int | None, currency: str) -> dict[str, Any] | None:
    return None if amount is None else {"amount": int(amount), "currency": currency}


class Claim(db.Model):
    __tablename__ = "claims"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    claim_number: Mapped[str] = mapped_column(String(20), unique=True)
    customer_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    policy_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    policy_number: Mapped[str | None] = mapped_column(String(40))
    # Snapshot of the policy's sum insured at submission time (ARCHITECTURE §7 rule 3).
    policy_sum_insured: Mapped[int] = mapped_column(BigInteger)
    claim_type: Mapped[str] = mapped_column(String(32))
    incident_date: Mapped[date] = mapped_column(Date)
    description: Mapped[str] = mapped_column(Text)
    claimed_amount: Mapped[int] = mapped_column(BigInteger)
    approved_amount: Mapped[int | None] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    status: Mapped[str] = mapped_column(String(16), index=True)
    decision_comment: Mapped[str | None] = mapped_column(Text)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    payout_id: Mapped[str | None] = mapped_column(String(64))
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    history: Mapped[list[ClaimHistory]] = relationship(order_by="ClaimHistory.at", lazy="selectin", viewonly=True)
    documents: Mapped[list[ClaimDocument]] = relationship(
        order_by="ClaimDocument.created_at", lazy="selectin", viewonly=True
    )

    __mapper_args__ = {"version_id_col": version}  # optimistic locking

    @property
    def claimed_money(self) -> dict[str, Any] | None:
        return money(self.claimed_amount, self.currency)

    @property
    def approved_money(self) -> dict[str, Any] | None:
        return money(self.approved_amount, self.currency)


class ClaimHistory(db.Model):
    """Append-only status history (FR-CLM-04). A DB trigger forbids UPDATE/DELETE."""

    __tablename__ = "claim_history"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    claim_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("claims.id"), index=True)
    from_status: Mapped[str | None] = mapped_column(String(16))
    to_status: Mapped[str] = mapped_column(String(16))
    actor_id: Mapped[str | None] = mapped_column(String(64))
    actor_role: Mapped[str | None] = mapped_column(String(16))
    comment: Mapped[str | None] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ClaimDocument(db.Model):
    __tablename__ = "claim_documents"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    claim_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("claims.id"), index=True)
    document_type: Mapped[str] = mapped_column(String(32))
    original_filename: Mapped[str] = mapped_column(String(255))
    mime_type: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(Integer)
    storage_key: Mapped[str] = mapped_column(String(255))
    sha256: Mapped[str | None] = mapped_column(String(64), index=True)  # duplicate-document signal (FR-CLM-10)
    uploaded_by: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


AuditLog = make_audit_model(db)
OutboxEvent, ProcessedEvent = make_event_models(db)

__all__ = ["CLAIM_NUMBER_SEQ", "AuditLog", "Claim", "ClaimDocument", "ClaimHistory", "OutboxEvent", "ProcessedEvent"]
