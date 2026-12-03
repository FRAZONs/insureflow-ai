"""Service-to-service endpoints (ADR-09, CONTRACTS.md §3). Blocked at the gateway."""

from __future__ import annotations

import io

from flask import send_file
from flask_smorest import Blueprint

from insureflow_common.auth import current_principal, require_service

from ..schemas import CustomerSummarySchema, KycBundleSchema
from ..services import customers_service, documents_service

blp = Blueprint("customers_internal", __name__, url_prefix="/internal", description="Internal (service-only)")


@blp.route("/customers/<uuid:customer_id>/summary", methods=["GET"])
@require_service
@blp.response(200, CustomerSummarySchema)
def customer_summary(customer_id):
    return customers_service.summary(customer_id)


@blp.route("/customers/<uuid:customer_id>/kyc-bundle", methods=["GET"])
@require_service
@blp.response(200, KycBundleSchema)
def kyc_bundle(customer_id):
    """AI KYC review material (FR-AI-16, ADR-23): SERVICE ``ai-agent`` only."""
    return documents_service.kyc_bundle(current_principal(), customer_id)


@blp.route("/customers/<uuid:customer_id>/documents/<uuid:doc_id>/content", methods=["GET"])
@require_service
@blp.alt_response(200, description="Raw document bytes (attachment)", success=True)
def kyc_document_content(customer_id, doc_id):
    """One KYC document's bytes for the AI KYC reviewer (FR-AI-16, ADR-23): SERVICE ``ai-agent`` only."""
    data, mime = documents_service.kyc_document_content(current_principal(), customer_id, doc_id)
    response = send_file(io.BytesIO(data), mimetype=mime, as_attachment=True, download_name="document")
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "private, no-store"
    return response
