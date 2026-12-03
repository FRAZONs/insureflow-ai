"""ADMIN-only AI claim review endpoints (FR-AI-13, ADR-22): read the advisory review, or ask for a new one.

There is no endpoint here that accepts or rejects a claim: the decision is ``PUT /api/claims/{id}/status`` in
claims-service, made by the admin.
"""

from __future__ import annotations

import uuid
from typing import Any

from flask_smorest import Blueprint

from app.schemas import ClaimReviewStateSchema
from harness import audit
from harness.sse import iso_z
from insureflow_common.auth import current_principal, require_roles
from review import service

blp = Blueprint("claim_reviews", __name__, url_prefix="/api/agent/claim-reviews", description="AI claim review")

ADVISORY = (
    "AI recommendation for the claims administrator. It is advisory only: the decision and the amount are "
    "yours. Check the cited documents before relying on it."
)


def _review(row) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "claim_id": str(row.claim_id),
        "claim_number": row.claim_number,
        "status": row.status,
        "recommendation": row.recommendation,
        "confidence": row.confidence,
        "summary": row.summary,
        "suggested_amount": (
            {"amount": row.suggested_amount, "currency": row.currency} if row.suggested_amount is not None else None
        ),
        "findings": row.findings or [],
        "rule_checks": row.rule_checks or [],
        "extracted_figures": row.extracted_figures or [],
        "missing_documents": row.missing_documents or [],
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


def _state(claim_id: uuid.UUID) -> dict[str, Any]:
    rows = service.reviews_for(claim_id)
    pending = service.pending_for(claim_id)
    return {
        "claim_id": str(claim_id),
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


@blp.route("/<uuid:claim_id>", methods=["GET"])
@require_roles("ADMIN")
@blp.response(200, ClaimReviewStateSchema)
def get_claim_review(claim_id):
    """The latest advisory AI review of a claim, its history, and whether a new review is queued (FR-AI-13)."""
    return _state(claim_id)


@blp.route("/<uuid:claim_id>/rerun", methods=["POST"])
@require_roles("ADMIN")
@blp.response(202, ClaimReviewStateSchema)
def rerun_claim_review(claim_id):
    """Queue a fresh review now. Earlier reviews are kept, never overwritten (FR-AI-13)."""
    principal = current_principal()
    service.request_review(claim_id, "admin_rerun", delay_seconds=0, requested_by=principal.sub)
    audit.record(
        user_id=principal.sub,
        role=principal.role,
        tool="claim_review",
        args={"claim_id": str(claim_id), "trigger": "admin_rerun"},
        outcome="RERUN_REQUESTED",
    )
    return _state(claim_id)
