"""Admin dashboard KPIs and audit trail for the billing area (FR-BIL-10, FR-ADM-01/02)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select

from insureflow_common.pagination import paginate

from ..domain import billing
from ..extensions import db
from ..models import AuditLog, Payment, Refund
from .payments_service import money


def _sum(stmt) -> int:
    return int(db.session.execute(stmt).scalar_one() or 0)


def stats() -> dict[str, Any]:
    now = datetime.now(UTC)
    collected_filter = (Payment.type == billing.TYPE_PREMIUM, Payment.status.in_(billing.COLLECTED_STATUSES))
    collected = _sum(select(func.coalesce(func.sum(Payment.amount), 0)).where(*collected_filter))
    collected_30d = _sum(
        select(func.coalesce(func.sum(Payment.amount), 0)).where(
            *collected_filter, Payment.paid_at >= now - timedelta(days=30)
        )
    )
    refunded = _sum(select(func.coalesce(func.sum(Refund.amount), 0)))
    refunds_count = _sum(select(func.count(Refund.id)))
    payouts = _sum(
        select(func.coalesce(func.sum(Payment.amount), 0)).where(
            Payment.type == billing.TYPE_PAYOUT, Payment.status == billing.SUCCEEDED
        )
    )
    by_status = dict(db.session.execute(select(Payment.status, func.count()).group_by(Payment.status)).all())
    by_type = dict(db.session.execute(select(Payment.type, func.count()).group_by(Payment.type)).all())
    return {
        "total_collected": money(collected),
        "total_refunded": money(refunded),
        "total_payouts": money(payouts),
        "net_revenue": money(collected - refunded),
        "revenue_last_30_days": money(collected_30d),
        "payments_by_status": {s: by_status.get(s, 0) for s in billing.PAYMENT_STATUSES},
        "payments_by_type": {t: by_type.get(t, 0) for t in billing.PAYMENT_TYPES},
        "refunds_count": refunds_count,
    }


def audit_page(page: int, per_page: int, action: str | None = None, resource_id: str | None = None) -> dict:
    stmt = select(AuditLog).order_by(AuditLog.occurred_at.desc())
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if resource_id:
        stmt = stmt.where(AuditLog.resource_id == resource_id)
    result = paginate(db.session, stmt, page, per_page)
    result["items"] = [row.to_dict() for row in result["items"]]
    return result
