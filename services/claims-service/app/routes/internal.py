"""Service-to-service endpoints (ADR-09, ADR-22). Blocked at the gateway; only the ai-agent identity may call them."""

from __future__ import annotations

from flask import make_response
from flask_smorest import Blueprint

from insureflow_common.auth import current_principal, require_service

from ..schemas import ReviewBundleSchema
from ..services import claims_service

blp = Blueprint("claims_internal", __name__, url_prefix="/internal", description="Internal (service-only)")


@blp.route("/claims/<uuid:claim_id>/review-bundle", methods=["GET"])
@require_service
@blp.response(200, ReviewBundleSchema)
def get_review_bundle(claim_id):
    """Claim, policy coverage, eligibility, document list and minimized claim history for the AI reviewer (FR-AI-13)."""
    return claims_service.review_bundle(current_principal(), claim_id)


@blp.route("/claims/<uuid:claim_id>/documents/<uuid:document_id>/content", methods=["GET"])
@require_service
@blp.response(200, content_type="application/octet-stream")
def get_document_content(claim_id, document_id):
    """The bytes of one claim document for the AI reviewer (FR-AI-13)."""
    data, mime = claims_service.document_content(current_principal(), claim_id, document_id)
    response = make_response(data)
    response.headers["Content-Type"] = mime
    response.headers["Content-Disposition"] = f'attachment; filename="{document_id}"'
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response
