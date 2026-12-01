"""Admin-editable billing configuration (FR-ADM-03, FR-BIL-06: GST rate is a configurable demo value)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from insureflow_common.models import record_audit

from ..domain.billing import DEFAULT_TAX_RATE_BPS
from ..extensions import db
from ..models import AuditLog, BillingSetting

TAX_RATE_KEY = "tax_rate_bps"


def _setting(key: str) -> BillingSetting | None:
    return db.session.execute(select(BillingSetting).where(BillingSetting.key == key)).scalar_one_or_none()


def tax_rate_bps() -> int:
    row = _setting(TAX_RATE_KEY)
    return row.value_int if row is not None else DEFAULT_TAX_RATE_BPS


def get_config() -> dict[str, Any]:
    return {"tax_rate_bps": tax_rate_bps()}


def update_config(data: dict[str, Any]) -> dict[str, Any]:
    row = _setting(TAX_RATE_KEY)
    old = row.value_int if row is not None else DEFAULT_TAX_RATE_BPS
    if row is None:
        row = BillingSetting(key=TAX_RATE_KEY, value_int=data["tax_rate_bps"])
        db.session.add(row)
    else:
        row.value_int = data["tax_rate_bps"]
    record_audit(
        db.session,
        AuditLog,
        "CONFIG_UPDATED",
        "billing_config",
        TAX_RATE_KEY,
        details={"old": old, "new": row.value_int},
    )
    db.session.commit()
    return get_config()
