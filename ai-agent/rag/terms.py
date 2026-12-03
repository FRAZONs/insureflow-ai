"""Claim timing from approved policy wording metadata (FR-AI-13, FR-AI-15).

The waiting period is read from the ``initial_waiting_days`` front matter of the product's POLICY_WORDING that was
in force on the policy start date (approved and versioned), never from retrieved text or the model.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from sqlalchemy import select

from app.extensions import db
from app.models import KnowledgeDocument


def wording_in_force(product_code: str, on: date) -> KnowledgeDocument | None:
    return db.session.execute(
        select(KnowledgeDocument)
        .where(
            KnowledgeDocument.product_code == product_code,
            KnowledgeDocument.doc_type == "POLICY_WORDING",
            KnowledgeDocument.status == "ACTIVE",
            KnowledgeDocument.initial_waiting_days.is_not(None),
            KnowledgeDocument.effective_from <= on,
            (KnowledgeDocument.effective_to.is_(None)) | (KnowledgeDocument.effective_to >= on),
        )
        .order_by(KnowledgeDocument.effective_from.desc(), KnowledgeDocument.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()


def claim_timing(product_code: str | None, start: date | str | None) -> dict[str, Any] | None:
    """When each kind of claim can be made on a policy that started on ``start``. None when the wording has no
    waiting period (then nothing is claimed about timing)."""
    if not product_code or not start:
        return None
    on = date.fromisoformat(start) if isinstance(start, str) else start
    row = wording_in_force(product_code, on)
    if row is None:
        return None
    days = int(row.initial_waiting_days or 0)
    return {
        "product_code": product_code,
        "policy_start": on.isoformat(),
        "initial_waiting_days": days,
        "accident_claims_from": on.isoformat(),
        "illness_claims_from": (on + timedelta(days=days)).isoformat(),
        "source": f"{row.title} v{row.version}",
        "note": (
            f"Accidents are covered from the first day. Illnesses that start in the first {days} days are not "
            "covered. Exclusions and other conditions in the policy wording still apply."
        ),
    }
