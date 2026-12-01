"""Admin dashboard KPIs and audit trail for the quotes area (FR-ADM-01/02)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select

from insureflow_common.pagination import paginate

from ..domain.states import CONVERTED, STATUSES
from ..domain.underwriting import DECISIONS
from ..extensions import db
from ..models import AuditLog, Quote


def stats() -> dict[str, Any]:
    by_status = dict(db.session.execute(select(Quote.status, func.count()).group_by(Quote.status)).all())
    by_decision = dict(db.session.execute(select(Quote.decision, func.count()).group_by(Quote.decision)).all())
    total = sum(by_status.values())
    unverified = db.session.execute(select(func.count(Quote.id)).where(Quote.profile_unverified.is_(True))).scalar_one()
    recent = db.session.execute(
        select(func.count(Quote.id)).where(Quote.created_at >= datetime.now(UTC) - timedelta(days=30))
    ).scalar_one()
    return {
        "quotes_total": total,
        "by_status": {s: by_status.get(s, 0) for s in STATUSES},
        "by_decision": {d: by_decision.get(d, 0) for d in DECISIONS},
        "profile_unverified": unverified,
        "quotes_last_30_days": recent,
        # Share of all quotes that became a policy (a ratio, not money).
        "conversion_rate": round(by_status.get(CONVERTED, 0) / total, 4) if total else 0.0,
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
