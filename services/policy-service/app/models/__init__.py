"""Policy Service persistence models (policy_db only)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import BigInteger, Boolean, Date, DateTime, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from insureflow_common.models import make_audit_model, make_event_models, utcnow

from ..extensions import db


class Product(db.Model):
    """Insurance product in the catalogue (FR-POL-01/02). Never hard-deleted."""

    __tablename__ = "products"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120))
    line: Mapped[str] = mapped_column(String(16), index=True)
    description: Mapped[str] = mapped_column(Text, default="")
    min_sum_insured_amount: Mapped[int] = mapped_column(BigInteger)
    max_sum_insured_amount: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    term_options_years: Mapped[list[int]] = mapped_column(JSONB, default=list)
    min_entry_age: Mapped[int] = mapped_column(Integer)
    max_entry_age: Mapped[int] = mapped_column(Integer)
    features: Mapped[list[str]] = mapped_column(JSONB, default=list)
    exclusions: Mapped[list[str]] = mapped_column(JSONB, default=list)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Policy(db.Model):
    """A customer's policy. Premium/coverage/term are an immutable snapshot of the quote (FR-POL-03)."""

    __tablename__ = "policies"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    policy_number: Mapped[str | None] = mapped_column(String(32), unique=True)
    customer_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    quote_id: Mapped[uuid.UUID] = mapped_column(Uuid, unique=True)
    product_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("products.id"))
    product_code: Mapped[str] = mapped_column(String(40))
    product_name: Mapped[str | None] = mapped_column(String(120))
    product_line: Mapped[str] = mapped_column(String(16), index=True)
    status: Mapped[str] = mapped_column(String(20), index=True)
    sum_insured_amount: Mapped[int] = mapped_column(BigInteger)
    premium_amount: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    term_years: Mapped[int] = mapped_column(Integer)
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    decision: Mapped[str] = mapped_column(String(16))
    decision_reasons: Mapped[list[str]] = mapped_column(JSONB, default=list)
    review_reason: Mapped[str | None] = mapped_column(String(500))
    cancellation_reason: Mapped[str | None] = mapped_column(String(500))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_payment_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    renewed_from_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("policies.id"))
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    # Optimistic locking: UPDATE ... WHERE version = :old (skill.md §6, §13).
    __mapper_args__ = {"version_id_col": version}


class PolicyEvent(db.Model):
    """Per-policy lifecycle history (status changes, payment attempts, refunds)."""

    __tablename__ = "policy_events"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    policy_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("policies.id", ondelete="CASCADE"), index=True)
    event_type: Mapped[str] = mapped_column(String(40))
    from_status: Mapped[str | None] = mapped_column(String(20))
    to_status: Mapped[str | None] = mapped_column(String(20))
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


AuditLog = make_audit_model(db)
OutboxEvent, ProcessedEvent = make_event_models(db)

__all__ = ["AuditLog", "OutboxEvent", "Policy", "PolicyEvent", "ProcessedEvent", "Product"]
