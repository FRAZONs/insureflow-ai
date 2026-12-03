"""KYC document use cases (FR-CUS-04/05/06)."""

from __future__ import annotations

import uuid
from typing import Any

from flask import current_app
from sqlalchemy import select
from werkzeug.utils import secure_filename

from insureflow_common.auth import Principal
from insureflow_common.errors import Conflict, Forbidden, NotFound, ValidationFailed
from insureflow_common.events import add_event
from insureflow_common.models import record_audit
from insureflow_common.storage import EXTENSIONS, get_storage, read_validated_upload

from ..domain import rules
from ..extensions import db
from ..models import AuditLog, Customer, KycDocument, OutboxEvent
from .customers_service import get_accessible

PRODUCER = "customer-service"
KYC_REVIEW_CLIENT_ID = "ai-agent"


def upload_document(principal: Principal, customer_id: uuid.UUID, form: dict[str, Any], file_storage) -> KycDocument:
    customer = get_accessible(principal, customer_id)
    doc_type = rules.normalize_doc_type(form["doc_type"])
    masked = None
    if form.get("id_number"):
        issue = rules.id_number_issue(doc_type, form["id_number"])
        if issue:
            raise ValidationFailed(details=[{"field": "id_number", "issue": issue}])
        masked = rules.mask_id_number(doc_type, form["id_number"])
    if not rules.can_transition(customer.kyc_status, rules.KYC_PENDING):
        raise Conflict("KYC is already verified; documents can no longer be added.", code="KYC_ALREADY_VERIFIED")

    data, mime = read_validated_upload(file_storage)
    storage = get_storage(current_app)
    key = storage.save(data, mime, prefix=f"customers/{customer.id}")
    document = KycDocument(
        customer_id=customer.id,
        doc_type=doc_type,
        id_number_masked=masked,
        storage_key=key,
        mime_type=mime,
        size_bytes=len(data),
        # Display only; never used as a storage path.
        original_filename=secure_filename(file_storage.filename or "")[:255] or None,
        uploaded_by=principal.sub,
    )
    previous = customer.kyc_status
    customer.kyc_status = rules.KYC_PENDING
    customer.kyc_rejection_reason = None
    db.session.add(document)
    db.session.flush()
    record_audit(
        db.session,
        AuditLog,
        "KYC_DOCUMENT_UPLOADED",
        "customer",
        customer.id,
        details={"document_id": str(document.id), "doc_type": doc_type, "kyc_from": previous},
    )
    # FR-AI-16 (ADR-23): schedules the advisory AI KYC review. No identity data in the event.
    add_event(
        db.session,
        OutboxEvent,
        "kyc.document_uploaded",
        {"customer_id": str(customer.id), "document_id": str(document.id), "doc_type": doc_type},
        PRODUCER,
    )
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        storage.delete(key)
        raise
    return document


def list_documents(principal: Principal, customer_id: uuid.UUID) -> list[KycDocument]:
    customer = get_accessible(principal, customer_id)
    stmt = select(KycDocument).where(KycDocument.customer_id == customer.id).order_by(KycDocument.created_at.desc())
    return list(db.session.execute(stmt).scalars())


def load_document(principal: Principal, customer_id: uuid.UUID, doc_id: uuid.UUID) -> tuple[KycDocument, bytes, str]:
    """Return the document row, its bytes and a safe download filename."""
    customer = get_accessible(principal, customer_id)
    document = db.session.get(KycDocument, doc_id)
    if document is None or document.customer_id != customer.id:
        raise NotFound("Document not found.", code="DOCUMENT_NOT_FOUND")
    try:
        data = get_storage(current_app).load(document.storage_key)
    except FileNotFoundError as exc:
        raise NotFound("Document not found.", code="DOCUMENT_NOT_FOUND") from exc
    filename = f"{document.doc_type.lower()}-{document.id}{EXTENSIONS.get(document.mime_type, '')}"
    return document, data, filename


# --------------------------------------------------------------------------- AI KYC review material (ADR-23)


def _ensure_kyc_reviewer(principal: Principal) -> None:
    """Only the ai-agent service identity may read KYC review material; other services get 403."""
    if not principal.is_service or principal.sub != KYC_REVIEW_CLIENT_ID:
        raise Forbidden()


def kyc_bundle(principal: Principal, customer_id: uuid.UUID) -> dict[str, Any]:
    """FR-AI-16: what the AI KYC reviewer may see: the identity fields to match and the document list.

    No gender, contact details, income, smoker status or occupation: they are not needed to check an ID.
    Only the masked number (last 4 characters) exists; the full number is never stored.
    """
    _ensure_kyc_reviewer(principal)
    customer = db.session.get(Customer, customer_id)
    if customer is None:
        raise NotFound("Customer not found.", code="CUSTOMER_NOT_FOUND")
    address = customer.address
    docs = db.session.execute(
        select(KycDocument).where(KycDocument.customer_id == customer.id).order_by(KycDocument.created_at)
    ).scalars()
    return {
        "customer": {
            "id": str(customer.id),
            "full_name": customer.full_name,
            "date_of_birth": customer.date_of_birth.isoformat(),
            "kyc_status": customer.kyc_status,
            "address": (
                {
                    "line1": address.line1,
                    "line2": address.line2,
                    "city": address.city,
                    "state": address.state,
                    "pincode": address.pincode,
                }
                if address
                else None
            ),
        },
        "documents": [
            {
                "id": str(d.id),
                "doc_type": d.doc_type,
                "id_number_masked": d.id_number_masked,
                "mime_type": d.mime_type,
                "size_bytes": d.size_bytes,
                "uploaded_on": d.created_at.date().isoformat(),
            }
            for d in docs
        ],
    }


def kyc_document_content(principal: Principal, customer_id: uuid.UUID, doc_id: uuid.UUID) -> tuple[bytes, str]:
    """FR-AI-16: the bytes of one KYC document, for the AI KYC reviewer only."""
    _ensure_kyc_reviewer(principal)
    document = db.session.get(KycDocument, doc_id)
    if document is None or document.customer_id != customer_id:
        raise NotFound("Document not found.", code="DOCUMENT_NOT_FOUND")
    try:
        return get_storage(current_app).load(document.storage_key), document.mime_type
    except FileNotFoundError as exc:
        raise NotFound("Document not found.", code="DOCUMENT_NOT_FOUND") from exc
