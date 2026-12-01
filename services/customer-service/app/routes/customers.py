"""Customer profile, KYC and agent-assignment endpoints (FR-CUS-01..10)."""

from __future__ import annotations

import io

from flask import send_file, url_for
from flask_smorest import Blueprint

from insureflow_common.auth import current_principal, require_roles

from ..schemas import (
    AgentAssignmentSchema,
    CustomerInputSchema,
    CustomerListQuerySchema,
    CustomerPageSchema,
    CustomerPatchSchema,
    CustomerSchema,
    DocumentFileSchema,
    DocumentListSchema,
    DocumentSchema,
    DocumentUploadFormSchema,
    KycDecisionSchema,
)
from ..services import customers_service, documents_service

blp = Blueprint("customers", __name__, url_prefix="/api/customers", description="Customer profiles and KYC")


@blp.route("", methods=["GET"])
@require_roles("ADMIN", "AGENT")
@blp.arguments(CustomerListQuerySchema, location="query")
@blp.response(200, CustomerPageSchema)
def list_customers(query):
    """ADMIN: all customers. AGENT: assigned customers only (FR-CUS-08/09)."""
    return customers_service.list_customers(current_principal(), query)


@blp.route("", methods=["POST"])
@require_roles("CLIENT")
@blp.arguments(CustomerInputSchema)
@blp.response(201, CustomerSchema)
def create_customer(data):
    """Create the caller's own profile; its id is the caller's user id (FR-CUS-01/02)."""
    customer = customers_service.create_customer(current_principal(), data)
    return customer, {"Location": url_for("customers.get_customer", customer_id=customer.id)}


@blp.route("/me", methods=["GET"])
@require_roles("CLIENT")
@blp.response(200, CustomerSchema)
def get_me():
    """The caller's own profile. 404 CUSTOMER_NOT_FOUND until it is created."""
    principal = current_principal()
    return customers_service.get_accessible(principal, customers_service.principal_uuid(principal))


@blp.route("/<uuid:customer_id>", methods=["GET"])
@require_roles("CLIENT", "AGENT", "ADMIN")
@blp.response(200, CustomerSchema)
def get_customer(customer_id):
    return customers_service.get_accessible(current_principal(), customer_id)


@blp.route("/<uuid:customer_id>", methods=["PUT"])
@require_roles("CLIENT", "AGENT", "ADMIN")
@blp.arguments(CustomerInputSchema)
@blp.response(200, CustomerSchema)
def replace_customer(data, customer_id):
    return customers_service.update_customer(current_principal(), customer_id, data)


@blp.route("/<uuid:customer_id>", methods=["PATCH"])
@require_roles("CLIENT", "AGENT", "ADMIN")
@blp.arguments(CustomerPatchSchema(partial=True))
@blp.response(200, CustomerSchema)
def patch_customer(data, customer_id):
    """Partial update (FR-CUS-10)."""
    return customers_service.update_customer(current_principal(), customer_id, data)


@blp.route("/<uuid:customer_id>/documents", methods=["POST"])
@require_roles("CLIENT", "AGENT")
@blp.arguments(DocumentUploadFormSchema, location="form")
@blp.arguments(DocumentFileSchema, location="files")
@blp.response(201, DocumentSchema)
def upload_document(form, files, customer_id):
    """Upload a KYC document: PDF/PNG/JPEG by magic bytes, max 5 MB. Sets KYC to PENDING (FR-CUS-04/05/06)."""
    document = documents_service.upload_document(current_principal(), customer_id, form, files["file"])
    location = url_for("customers.download_document", customer_id=customer_id, doc_id=document.id)
    return document, {"Location": location}


@blp.route("/<uuid:customer_id>/documents", methods=["GET"])
@require_roles("CLIENT", "AGENT", "ADMIN")
@blp.response(200, DocumentListSchema)
def list_documents(customer_id):
    return {"items": documents_service.list_documents(current_principal(), customer_id)}


@blp.route("/<uuid:customer_id>/documents/<uuid:doc_id>", methods=["GET"])
@require_roles("CLIENT", "AGENT", "ADMIN")
@blp.alt_response(200, description="The document file (Content-Disposition: attachment)", success=True)
def download_document(customer_id, doc_id):
    document, data, filename = documents_service.load_document(current_principal(), customer_id, doc_id)
    response = send_file(io.BytesIO(data), mimetype=document.mime_type, as_attachment=True, download_name=filename)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "private, no-store"
    return response


@blp.route("/<uuid:customer_id>/kyc", methods=["PUT"])
@require_roles("ADMIN")
@blp.arguments(KycDecisionSchema)
@blp.response(200, CustomerSchema)
def decide_kyc(data, customer_id):
    """Verify or reject a PENDING KYC (FR-CUS-06/07). REJECTED needs a reason."""
    return customers_service.decide_kyc(customer_id, data["status"], data.get("reason"))


@blp.route("/<uuid:customer_id>/agent", methods=["PUT"])
@require_roles("ADMIN")
@blp.arguments(AgentAssignmentSchema)
@blp.response(200, CustomerSchema)
def assign_agent(data, customer_id):
    """Assign (or unassign with null) an AGENT (FR-CUS-09)."""
    return customers_service.assign_agent(customer_id, data["agent_id"])
