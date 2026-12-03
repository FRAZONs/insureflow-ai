"""Customer Service persistence models (customer_db only)."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from insureflow_common.models import make_audit_model, make_event_models, utcnow

from ..domain.rules import KYC_NOT_STARTED, calculate_age
from ..extensions import db


class Customer(db.Model):
    """One profile per CLIENT user; ``id`` equals the identity user id (JWT ``sub``) (FR-CUS-01)."""

    __tablename__ = "customers"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    full_name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(254), index=True)
    phone: Mapped[str] = mapped_column(String(20))
    date_of_birth: Mapped[date] = mapped_column(Date)
    gender: Mapped[str] = mapped_column(String(8))
    smoker: Mapped[bool] = mapped_column(Boolean, default=False)
    annual_income_band: Mapped[str] = mapped_column(String(16))
    occupation: Mapped[str | None] = mapped_column(String(100))
    kyc_status: Mapped[str] = mapped_column(String(16), default=KYC_NOT_STARTED, index=True)
    kyc_rejection_reason: Mapped[str | None] = mapped_column(String(500))
    kyc_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    assigned_agent_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    addresses: Mapped[list[Address]] = relationship(
        back_populates="customer", lazy="selectin", cascade="all, delete-orphan", order_by="Address.created_at"
    )

    @property
    def age(self) -> int:
        return calculate_age(self.date_of_birth, datetime.now(UTC).date())

    @property
    def address(self) -> Address | None:
        """The primary address (FR-CUS-03: exactly one primary)."""
        return next((a for a in self.addresses if a.is_primary), None)


class Address(db.Model):
    __tablename__ = "addresses"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    customer_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("customers.id", ondelete="CASCADE"), index=True)
    type: Mapped[str] = mapped_column(String(16), default="RESIDENTIAL")
    is_primary: Mapped[bool] = mapped_column(Boolean, default=True)
    line1: Mapped[str] = mapped_column(String(200))
    line2: Mapped[str | None] = mapped_column(String(200))
    city: Mapped[str] = mapped_column(String(100))
    state: Mapped[str] = mapped_column(String(100))
    pincode: Mapped[str] = mapped_column(String(6))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    customer: Mapped[Customer] = relationship(back_populates="addresses")


class KycDocument(db.Model):
    __tablename__ = "kyc_documents"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    customer_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("customers.id", ondelete="CASCADE"), index=True)
    doc_type: Mapped[str] = mapped_column(String(32))
    id_number_masked: Mapped[str | None] = mapped_column(String(32))
    storage_key: Mapped[str] = mapped_column(String(255), unique=True)
    mime_type: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(Integer)
    original_filename: Mapped[str | None] = mapped_column(String(255))
    uploaded_by: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


AuditLog = make_audit_model(db)
OutboxEvent, ProcessedEvent = make_event_models(db)

__all__ = ["Address", "AuditLog", "Customer", "KycDocument"]
