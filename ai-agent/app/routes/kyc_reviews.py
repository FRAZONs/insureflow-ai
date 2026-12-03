"""ADMIN-only AI KYC review endpoints (FR-AI-16, ADR-23): read the advisory review, or ask for a new one.

There is no endpoint here that verifies or rejects KYC: that decision is made by the admin in customer-service.
"""

from __future__ import annotations

import uuid
from typing import Any

from flask_smorest import Blueprint

from app.schemas import KycReviewStateSchema
from harness import audit
from harness.sse import iso_z
from insureflow_common.auth import current_principal, require_roles
from review import kyc_service

blp = Blueprint("kyc_reviews", __name__, url_prefix="/api/agent/kyc-reviews", description="AI KYC review")

ADVISORY = (
    "AI check of the identity documents for the administrator. It is advisory only: the KYC decision is yours. "
    "Open the documents before relying on it."
)


def _review(row) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "customer_id": str(row.customer_id),
        "status": row.status,
        "recommendation": row.recommendation,
        "confidence": row.confidence,
        "summary": row.summary,
        "findings": row.findings or [],
        "rule_checks": row.rule_checks or [],
        "documents": row.documents or [],
        "sources": row.sources or [],
        "guard_notes": row.guard_notes or [],
        "mode": row.mode,
        "model": row.model,
        "trigger": row.trigger,
        "error_code": row.error_code,
        "advisory": ADVISORY,
        "created_at": iso_z(row.created_at),
    }


def _state(customer_id: uuid.UUID) -> dict[str, Any]:
    rows = kyc_service.reviews_for(customer_id)
    pending = kyc_service.pending_for(customer_id)
    return {
        "customer_id": str(customer_id),
        "latest": _review(rows[0]) if rows else None,
        "history": [
            {
                "id": str(r.id),
                "status": r.status,
                "recommendation": r.recommendation,
                "mode": r.mode,
                "trigger": r.trigger,
                "created_at": iso_z(r.created_at),
            }
            for r in rows
        ],
        "pending": (
            {
                "trigger": pending.trigger,
                "due_at": iso_z(pending.due_at),
                "attempts": pending.attempts,
                "last_error": pending.last_error,
            }
            if pending
            else None
        ),
    }


@blp.route("/<uuid:customer_id>", methods=["GET"])
@require_roles("ADMIN")
@blp.response(200, KycReviewStateSchema)
def get_kyc_review(customer_id):
    """The latest advisory AI KYC review for a customer, its history, and whether one is queued (FR-AI-16)."""
    return _state(customer_id)


@blp.route("/<uuid:customer_id>/rerun", methods=["POST"])
@require_roles("ADMIN")
@blp.response(202, KycReviewStateSchema)
def rerun_kyc_review(customer_id):
    """Queue a fresh KYC review now. Earlier reviews are kept (FR-AI-16)."""
    principal = current_principal()
    kyc_service.request_review(customer_id, "admin_rerun", delay_seconds=0, requested_by=principal.sub)
    audit.record(
        user_id=principal.sub,
        role=principal.role,
        tool="kyc_review",
        args={"customer_id": str(customer_id), "trigger": "admin_rerun"},
        outcome="RERUN_REQUESTED",
    )
    return _state(customer_id)
