"""Quote Service persistence models (quote_db only)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, Boolean, DateTime, Integer, String, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from insureflow_common.models import make_audit_model, utcnow

from ..extensions import db


class Quote(db.Model):
    """A priced, underwritten quote. Immutable except for its status (FR-QUO-05)."""

    __tablename__ = "quotes"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    customer_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    product_code: Mapped[str] = mapped_column(String(64))
    product_line: Mapped[str] = mapped_column(String(16))
    sum_insured_amount: Mapped[int] = mapped_column(BigInteger)
    premium_amount: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    term_years: Mapped[int] = mapped_column(Integer)
    breakdown: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    decision: Mapped[str] = mapped_column(String(16), index=True)
    decision_reasons: Mapped[list[str]] = mapped_column(JSONB, default=list)
    status: Mapped[str] = mapped_column(String(16), index=True)
    valid_until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    risk_inputs: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    rule_version: Mapped[int] = mapped_column(Integer)
    profile_unverified: Mapped[bool] = mapped_column(Boolean, default=False)
    policy_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    converted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    version: Mapped[int] = mapped_column(Integer, default=1)

    __mapper_args__ = {"version_id_col": version}

    @property
    def sum_insured(self) -> dict[str, Any]:
        return {"amount": self.sum_insured_amount, "currency": self.currency}

    @property
    def premium(self) -> dict[str, Any]:
        return {"amount": self.premium_amount, "currency": self.currency}


AuditLog = make_audit_model(db)

__all__ = ["AuditLog", "Quote"]
