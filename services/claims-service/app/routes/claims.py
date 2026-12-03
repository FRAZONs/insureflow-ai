"""Claim endpoints (ARCHITECTURE §3.5). Thin HTTP layer: parse -> service -> serialize."""

from __future__ import annotations

import io

from flask import send_file, url_for
from flask_smorest import Blueprint

from insureflow_common.auth import current_principal, require_roles

from ..schemas import (
    ClaimCreateSchema,
    ClaimDetailSchema,
    ClaimInsightsSchema,
    ClaimListQuerySchema,
    ClaimPageSchema,
    ClaimUpdateSchema,
    CustomerClaimsQuerySchema,
    DocumentSchema,
    DocumentUploadFileSchema,
    DocumentUploadFormSchema,
    StatusChangeSchema,
)
from ..services import claims_service

blp = Blueprint("claims", __name__, url_prefix="/api/claims", description="Claims")


@blp.route("", methods=["POST"])
@require_roles("CLIENT")
@blp.arguments(ClaimCreateSchema)
@blp.response(201, ClaimDetailSchema)
def submit_claim(data):
    """Submit a claim against an ACTIVE, owned policy (FR-CLM-01/02/09)."""
    claim = claims_service.submit_claim(current_principal(), data)
    return claim, {"Location": url_for("claims.get_claim", claim_id=claim.id)}


@blp.route("", methods=["GET"])
@require_roles("ADMIN")
@blp.arguments(ClaimListQuerySchema, location="query")
@blp.response(200, ClaimPageSchema)
def list_claims(query):
    """All claims with filters (FR-CLM-08)."""
    return claims_service.list_claims(query)


@blp.route("/customer/<uuid:customer_id>", methods=["GET"])
@require_roles("CLIENT", "ADMIN")
@blp.arguments(CustomerClaimsQuerySchema, location="query")
@blp.response(200, ClaimPageSchema)
def list_customer_claims(query, customer_id):
    """A customer's claims (own CLIENT or ADMIN, FR-CLM-08)."""
    return claims_service.list_customer_claims(current_principal(), customer_id, query)


@blp.route("/<uuid:claim_id>", methods=["GET"])
@require_roles("CLIENT", "ADMIN")
@blp.response(200, ClaimDetailSchema)
def get_claim(claim_id):
    """A claim with its status history and documents."""
    return claims_service.get_claim(current_principal(), claim_id)


@blp.route("/<uuid:claim_id>/insights", methods=["GET"])
@require_roles("ADMIN")
@blp.response(200, ClaimInsightsSchema)
def get_insights(claim_id):
    """Policy timeline and fraud signals for the administrator (FR-CLM-10). Signals never decide a claim."""
    return claims_service.claim_insights(current_principal(), claim_id)


@blp.route("/<uuid:claim_id>", methods=["PATCH"])
@require_roles("CLIENT")
@blp.arguments(ClaimUpdateSchema)
@blp.response(200, ClaimDetailSchema)
def update_claim(data, claim_id):
    """Edit description/claimed amount while SUBMITTED (own CLIENT)."""
    return claims_service.update_claim(current_principal(), claim_id, data)


@blp.route("/<uuid:claim_id>/status", methods=["PUT"])
@require_roles("ADMIN")
@blp.arguments(StatusChangeSchema)
@blp.response(200, ClaimDetailSchema)
def change_status(data, claim_id):
    """Move a claim through the state machine (FR-CLM-03/04/05)."""
    return claims_service.change_status(current_principal(), claim_id, data)


@blp.route("/<uuid:claim_id>/documents", methods=["POST"])
@require_roles("CLIENT")
@blp.arguments(DocumentUploadFileSchema, location="files")
@blp.arguments(DocumentUploadFormSchema, location="form")
@blp.response(201, DocumentSchema)
def upload_document(files, form, claim_id):
    """Upload a supporting document: PDF/PNG/JPEG, max 5 MB, up to 10 per claim (FR-CLM-06)."""
    return claims_service.add_document(current_principal(), claim_id, files["file"], form["document_type"])


@blp.route("/<uuid:claim_id>/documents", methods=["GET"])
@require_roles("CLIENT", "ADMIN")
@blp.response(200, DocumentSchema(many=True))
def list_documents(claim_id):
    """Document metadata for a claim."""
    return claims_service.list_documents(current_principal(), claim_id)


@blp.route("/<uuid:claim_id>/documents/<uuid:document_id>", methods=["GET"])
@require_roles("CLIENT", "ADMIN")
@blp.alt_response(200, description="The document file (Content-Disposition: attachment)", success=True)
def download_document(claim_id, document_id):
    """Download one supporting document: the claim's owner or ADMIN (FR-CLM-06)."""
    document, data, filename = claims_service.load_document(current_principal(), claim_id, document_id)
    response = send_file(io.BytesIO(data), mimetype=document.mime_type, as_attachment=True, download_name=filename)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "private, no-store"
    return response
