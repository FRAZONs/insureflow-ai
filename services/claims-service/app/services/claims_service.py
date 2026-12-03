"""Claim use cases: submission, ownership, status changes, documents (FR-CLM-01..09)."""

from __future__ import annotations

import hashlib
import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from flask import current_app
from sqlalchemy import func, select
from sqlalchemy.orm.exc import StaleDataError
from werkzeug.utils import secure_filename

from insureflow_common import ROLE_ADMIN, ROLE_CLIENT
from insureflow_common.auth import Principal
from insureflow_common.errors import (
    AppError,
    BusinessRuleViolation,
    Conflict,
    Forbidden,
    NotFound,
    ValidationFailed,
)
from insureflow_common.events import add_event
from insureflow_common.models import record_audit
from insureflow_common.pagination import paginate
from insureflow_common.patterns import scan_text
from insureflow_common.storage import get_storage, read_validated_upload

from ..clients import policy_client
from ..domain import DomainError, InvalidDecision, InvalidTransition
from ..domain import claim_state as sm
from ..domain import signals as sig
from ..domain.eligibility import eligibility_problems, format_claim_number, is_owner, remaining_sum_insured
from ..extensions import db
from ..models import CLAIM_NUMBER_SEQ, AuditLog, Claim, ClaimDocument, ClaimHistory, OutboxEvent, money

log = logging.getLogger(__name__)

PRODUCER = "claims-service"
SYSTEM_ACTOR = "billing-service"
# The only service identity allowed to read claim review material (ADR-22, FR-AI-13).
REVIEW_CLIENT_ID = "ai-agent"
PREVIOUS_CLAIMS_LIMIT = 10


# --------------------------------------------------------------------------- helpers


def _to_app_error(err: DomainError) -> AppError:
    if isinstance(err, InvalidTransition):
        return Conflict(err.message, code=err.code, details=err.details)
    if isinstance(err, InvalidDecision):
        return ValidationFailed(err.message, code=err.code, details=err.details)
    return BusinessRuleViolation(err.message, code=err.code, details=err.details)


def _customer_id(principal: Principal) -> uuid.UUID:
    try:
        return uuid.UUID(principal.sub)
    except ValueError as exc:
        raise Forbidden() from exc


def _claim_not_found() -> NotFound:
    return NotFound("Claim not found.", code="CLAIM_NOT_FOUND")


def _commit() -> None:
    try:
        db.session.commit()
    except StaleDataError as exc:
        db.session.rollback()
        raise Conflict(
            "The claim was modified by another request. Reload and try again.", code="CONCURRENT_MODIFICATION"
        ) from exc


def approved_total(policy_id: uuid.UUID, exclude_claim_id: uuid.UUID | None = None) -> int:
    """Sum of approved amounts already committed on a policy (APPROVED + SETTLED claims)."""
    stmt = select(func.coalesce(func.sum(Claim.approved_amount), 0)).where(
        Claim.policy_id == policy_id, Claim.status.in_(sm.COMMITTED_STATUSES)
    )
    if exclude_claim_id is not None:
        stmt = stmt.where(Claim.id != exclude_claim_id)
    return int(db.session.execute(stmt).scalar_one())


def _record_transition(
    claim: Claim, to_status: str, *, actor_id: str | None, actor_role: str | None, comment: str | None
) -> None:
    """History row + audit row + ``claim.status_changed`` outbox row, all in the caller's transaction."""
    from_status = claim.status
    claim.status = to_status
    db.session.add(
        ClaimHistory(
            claim_id=claim.id,
            from_status=from_status,
            to_status=to_status,
            actor_id=actor_id,
            actor_role=actor_role,
            comment=comment,
        )
    )
    add_event(
        db.session,
        OutboxEvent,
        "claim.status_changed",
        {
            "claim_id": str(claim.id),
            "customer_id": str(claim.customer_id),
            "from_status": from_status,
            "to_status": to_status,
        },
        PRODUCER,
    )
    record_audit(
        db.session,
        AuditLog,
        "CLAIM_STATUS_CHANGED",
        "claim",
        claim.id,
        details={"from_status": from_status, "to_status": to_status, "claim_number": claim.claim_number},
        actor_id=actor_id,
        actor_role=actor_role,
    )


def _load(claim_id: uuid.UUID, *, for_update: bool = False) -> Claim:
    stmt = select(Claim).where(Claim.id == claim_id)
    if for_update:
        stmt = stmt.with_for_update()
    claim = db.session.execute(stmt).scalar_one_or_none()
    if claim is None:
        raise _claim_not_found()
    return claim


def _ensure_visible(principal: Principal, claim: Claim) -> None:
    """CLIENT sees only own claims (404 otherwise, to avoid enumeration). ADMIN sees all."""
    if principal.role == ROLE_ADMIN:
        return
    if principal.role != ROLE_CLIENT:
        raise Forbidden()
    if claim.customer_id != _customer_id(principal):
        raise _claim_not_found()


def _ensure_owner(principal: Principal, claim: Claim) -> None:
    if principal.role != ROLE_CLIENT or claim.customer_id != _customer_id(principal):
        raise _claim_not_found()


def _check_eligibility(policy, *, incident_date, money: dict[str, Any], already_approved: int) -> None:
    problems = eligibility_problems(
        policy,
        incident_date=incident_date,
        claimed_amount=money["amount"],
        claimed_currency=money["currency"],
        already_approved=already_approved,
        today=datetime.now(UTC).date(),
    )
    if problems:
        raise BusinessRuleViolation(
            "The claim is not eligible under this policy.", code="CLAIM_NOT_ELIGIBLE", details=problems
        )


# --------------------------------------------------------------------------- submission


def submit_claim(principal: Principal, data: dict[str, Any]) -> Claim:
    """FR-CLM-01/02/09: verify eligibility with policy-service (fail closed) and create the claim."""
    customer_id = _customer_id(principal)
    policy = policy_client.get_policy(data["policy_id"])
    if policy is None or not is_owner(policy, str(customer_id)):
        raise NotFound("Policy not found.", code="POLICY_NOT_FOUND")

    claimed = data["claimed_amount"]
    _check_eligibility(
        policy,
        incident_date=data["incident_date"],
        money=claimed,
        already_approved=approved_total(data["policy_id"]),
    )

    sequence = db.session.execute(select(CLAIM_NUMBER_SEQ.next_value())).scalar_one()
    claim = Claim(
        id=uuid.uuid4(),
        claim_number=format_claim_number(datetime.now(UTC).year, sequence),
        customer_id=customer_id,
        policy_id=data["policy_id"],
        policy_number=policy.policy_number,
        policy_sum_insured=policy.sum_insured,
        claim_type=data["claim_type"],
        incident_date=data["incident_date"],
        description=data["description"].strip(),
        claimed_amount=claimed["amount"],
        currency=claimed["currency"],
        status=sm.SUBMITTED,
    )
    db.session.add(claim)
    db.session.flush()
    db.session.add(
        ClaimHistory(
            claim_id=claim.id,
            from_status=None,
            to_status=sm.SUBMITTED,
            actor_id=principal.sub,
            actor_role=principal.role,
            comment="Claim submitted",
        )
    )
    record_audit(
        db.session,
        AuditLog,
        "CLAIM_SUBMITTED",
        "claim",
        claim.id,
        details={"claim_number": claim.claim_number, "policy_id": str(claim.policy_id), "amount": claim.claimed_amount},
    )
    add_event(
        db.session,
        OutboxEvent,
        "claim.submitted",
        {"claim_id": str(claim.id), "claim_number": claim.claim_number, "policy_id": str(claim.policy_id)},
        PRODUCER,
    )
    _commit()
    return claim


# --------------------------------------------------------------------------- reads


def get_claim(principal: Principal, claim_id: uuid.UUID) -> Claim:
    claim = _load(claim_id)
    _ensure_visible(principal, claim)
    return claim


def list_claims(query: dict[str, Any]) -> dict[str, Any]:
    """FR-CLM-08 (ADMIN): all claims with status/date filters and pagination."""
    stmt = select(Claim).order_by(Claim.created_at.desc())
    if query.get("status"):
        stmt = stmt.where(Claim.status == query["status"])
    if query.get("policy_id"):
        stmt = stmt.where(Claim.policy_id == query["policy_id"])
    if query.get("from_"):
        stmt = stmt.where(func.date(Claim.created_at) >= query["from_"])
    if query.get("to"):
        stmt = stmt.where(func.date(Claim.created_at) <= query["to"])
    return paginate(db.session, stmt, query["page"], query["per_page"])


def list_customer_claims(principal: Principal, customer_id: uuid.UUID, query: dict[str, Any]) -> dict[str, Any]:
    """FR-CLM-08 (CLIENT own, ADMIN any)."""
    if principal.role == ROLE_CLIENT:
        if _customer_id(principal) != customer_id:
            raise NotFound("Customer not found.", code="CUSTOMER_NOT_FOUND")
    elif principal.role != ROLE_ADMIN:
        raise Forbidden()
    stmt = select(Claim).where(Claim.customer_id == customer_id).order_by(Claim.created_at.desc())
    if query.get("status"):
        stmt = stmt.where(Claim.status == query["status"])
    return paginate(db.session, stmt, query["page"], query["per_page"])


# --------------------------------------------------------------------------- client edit


def update_claim(principal: Principal, claim_id: uuid.UUID, data: dict[str, Any]) -> Claim:
    """Edit description / claimed amount while SUBMITTED (own CLIENT only, A-05)."""
    claim = _load(claim_id, for_update=True)
    _ensure_owner(principal, claim)
    if claim.status != sm.SUBMITTED:
        raise Conflict("A claim can only be edited while it is SUBMITTED.", code="CLAIM_NOT_EDITABLE")
    changes: dict[str, Any] = {}
    if "claimed_amount" in data:
        new_amount = data["claimed_amount"]
        policy = policy_client.get_policy(claim.policy_id)
        if policy is None or not is_owner(policy, str(claim.customer_id)):
            raise NotFound("Policy not found.", code="POLICY_NOT_FOUND")
        _check_eligibility(
            policy,
            incident_date=claim.incident_date,
            money=new_amount,
            already_approved=approved_total(claim.policy_id),
        )
        changes["claimed_amount"] = {"from": claim.claimed_amount, "to": new_amount["amount"]}
        claim.claimed_amount = new_amount["amount"]
        claim.policy_sum_insured = policy.sum_insured
    if "description" in data:
        claim.description = data["description"].strip()
        changes["description"] = True
    record_audit(db.session, AuditLog, "CLAIM_UPDATED", "claim", claim.id, details=changes)
    add_event(
        db.session,
        OutboxEvent,
        "claim.updated",
        {"claim_id": str(claim.id), "claim_number": claim.claim_number, "changed": sorted(changes)},
        PRODUCER,
    )
    _commit()
    return claim


# --------------------------------------------------------------------------- admin decisions


def change_status(principal: Principal, claim_id: uuid.UUID, data: dict[str, Any]) -> Claim:
    """FR-CLM-03/04/05/07: enforce the state machine; APPROVED writes ``claim.approved`` to the outbox."""
    claim = _load(claim_id, for_update=True)
    to_status = data["status"]
    comment = (data.get("comment") or "").strip() or None
    approved = data.get("approved_amount")
    approved_amount = approved["amount"] if approved else None
    try:
        sm.assert_transition(claim.status, to_status, sm.ACTOR_ADMIN)
        remaining = None
        if to_status == sm.APPROVED:
            remaining = remaining_sum_insured(
                claim.policy_sum_insured, approved_total(claim.policy_id, exclude_claim_id=claim.id)
            )
        sm.validate_decision(
            to_status,
            comment=comment,
            approved_amount=approved_amount,
            claimed_amount=claim.claimed_amount,
            remaining_sum_insured=remaining,
        )
    except DomainError as err:
        raise _to_app_error(err) from err

    if to_status in (sm.APPROVED, sm.REJECTED):
        claim.decision_comment = comment
        claim.decided_at = datetime.now(UTC)
    if to_status == sm.APPROVED:
        claim.approved_amount = approved_amount
    _record_transition(claim, to_status, actor_id=principal.sub, actor_role=principal.role, comment=comment)
    if to_status == sm.APPROVED:
        add_event(
            db.session,
            OutboxEvent,
            "claim.approved",
            {
                "claim_id": str(claim.id),
                "claim_number": claim.claim_number,
                "policy_id": str(claim.policy_id),
                "customer_id": str(claim.customer_id),
                "approved_amount": {"amount": approved_amount, "currency": claim.currency},
            },
            PRODUCER,
        )
    if to_status in (sm.APPROVED, sm.REJECTED):
        record_audit(
            db.session,
            AuditLog,
            f"CLAIM_{to_status}",
            "claim",
            claim.id,
            details={"claim_number": claim.claim_number, "approved_amount": approved_amount},
        )
    _commit()
    return claim


# --------------------------------------------------------------------------- events


def apply_payout_succeeded(envelope: dict[str, Any]) -> None:
    """FR-CLM-07: ``payout.succeeded`` moves APPROVED -> SETTLED. Runs inside ``handle_once`` (it commits)."""
    data = envelope.get("data") or {}
    try:
        claim_id = uuid.UUID(str(data.get("claim_id")))
    except ValueError:
        log.warning("payout.succeeded without a valid claim_id", extra={"event_id": envelope.get("event_id")})
        return
    claim = db.session.execute(select(Claim).where(Claim.id == claim_id).with_for_update()).scalar_one_or_none()
    if claim is None:
        log.warning("payout.succeeded for unknown claim", extra={"claim_id": str(claim_id)})
        return
    if claim.status == sm.SETTLED:
        return  # already settled by an earlier event
    if not sm.can_transition(claim.status, sm.SETTLED, sm.ACTOR_SYSTEM):
        log.warning(
            "payout.succeeded for claim not in APPROVED", extra={"claim_id": str(claim_id), "status": claim.status}
        )
        return
    claim.settled_at = datetime.now(UTC)
    claim.payout_id = str(data.get("payout_id") or "")[:64] or None
    _record_transition(
        claim,
        sm.SETTLED,
        actor_id=SYSTEM_ACTOR,
        actor_role="SYSTEM",
        comment=f"Payout {claim.payout_id} succeeded" if claim.payout_id else "Payout succeeded",
    )


# --------------------------------------------------------------------------- documents


def add_document(principal: Principal, claim_id: uuid.UUID, file_storage, document_type: str) -> ClaimDocument:
    """FR-CLM-06: magic-byte MIME allow-list, <= 5 MB, random storage key, max 10 per claim."""
    claim = _load(claim_id, for_update=True)
    _ensure_owner(principal, claim)
    if claim.status in sm.TERMINAL:
        raise Conflict("Documents cannot be added to a closed claim.", code="CLAIM_CLOSED")
    limit = int(current_app.config.get("MAX_DOCUMENTS_PER_CLAIM", 10))
    count = db.session.execute(
        select(func.count(ClaimDocument.id)).where(ClaimDocument.claim_id == claim.id)
    ).scalar_one()
    if count >= limit:
        raise BusinessRuleViolation(f"A claim can have at most {limit} documents.", code="DOCUMENT_LIMIT_REACHED")
    data, mime = read_validated_upload(file_storage)
    storage = get_storage(current_app)
    key = storage.save(data, mime, f"claims/{claim.id}")
    document = ClaimDocument(
        claim_id=claim.id,
        document_type=document_type,
        original_filename=(secure_filename(file_storage.filename or "") or "document")[:255],
        mime_type=mime,
        size_bytes=len(data),
        storage_key=key,
        sha256=hashlib.sha256(data).hexdigest(),
        uploaded_by=principal.sub,
    )
    db.session.add(document)
    record_audit(
        db.session,
        AuditLog,
        "CLAIM_DOCUMENT_UPLOADED",
        "claim",
        claim.id,
        details={"document_type": document_type, "mime_type": mime, "size_bytes": len(data)},
    )
    db.session.flush()  # assigns document.id for the event
    add_event(
        db.session,
        OutboxEvent,
        "claim.document_uploaded",
        {"claim_id": str(claim.id), "document_id": str(document.id), "document_type": document_type},
        PRODUCER,
    )
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        storage.delete(key)
        raise
    return document


def list_documents(principal: Principal, claim_id: uuid.UUID) -> list[ClaimDocument]:
    claim = get_claim(principal, claim_id)
    return list(
        db.session.execute(
            select(ClaimDocument).where(ClaimDocument.claim_id == claim.id).order_by(ClaimDocument.created_at)
        ).scalars()
    )


DOWNLOAD_EXTENSIONS = {"application/pdf": ".pdf", "image/png": ".png", "image/jpeg": ".jpg"}


def load_document(
    principal: Principal, claim_id: uuid.UUID, document_id: uuid.UUID
) -> tuple[ClaimDocument, bytes, str]:
    """FR-CLM-06: one document's row, bytes and a safe filename, for the claim's owner or ADMIN (404 otherwise)."""
    claim = get_claim(principal, claim_id)
    document = db.session.execute(
        select(ClaimDocument).where(ClaimDocument.id == document_id, ClaimDocument.claim_id == claim.id)
    ).scalar_one_or_none()
    if document is None:
        raise NotFound("Document not found.", code="DOCUMENT_NOT_FOUND")
    try:
        data = get_storage(current_app).load(document.storage_key)
    except FileNotFoundError as exc:
        raise NotFound("Document not found.", code="DOCUMENT_NOT_FOUND") from exc
    filename = f"{document.document_type.lower()}-{document.id}{DOWNLOAD_EXTENSIONS.get(document.mime_type, '')}"
    return document, data, filename


# --------------------------------------------------------------------------- AI review material (ADR-22)


def _ensure_review_client(principal: Principal) -> None:
    """Only the ai-agent service identity may read review material; other services get 403."""
    if not principal.is_service or principal.sub != REVIEW_CLIENT_ID:
        raise Forbidden()


def _previous_claims(claim: Claim) -> dict[str, Any]:
    """The customer's other claims, minimized: no descriptions, documents or identifiers beyond the policy link."""
    others = list(
        db.session.execute(
            select(Claim)
            .where(Claim.customer_id == claim.customer_id, Claim.id != claim.id)
            .order_by(Claim.created_at.desc())
        ).scalars()
    )
    by_status: dict[str, int] = {}
    for other in others:
        by_status[other.status] = by_status.get(other.status, 0) + 1
    return {
        "count": len(others),
        "by_status": by_status,
        "recent": [
            {
                "same_policy": other.policy_id == claim.policy_id,
                "claim_type": other.claim_type,
                "incident_date": other.incident_date.isoformat(),
                "status": other.status,
                "claimed_amount": other.claimed_money,
                "approved_amount": other.approved_money,
                "submitted_on": other.created_at.date().isoformat(),
            }
            for other in others[:PREVIOUS_CLAIMS_LIMIT]
        ],
    }


def _other_claims(claim: Claim) -> list[sig.OtherClaim]:
    rows = db.session.execute(
        select(Claim).where(Claim.customer_id == claim.customer_id, Claim.id != claim.id).order_by(Claim.created_at)
    ).scalars()
    return [
        sig.OtherClaim(
            claim_number=o.claim_number,
            same_policy=o.policy_id == claim.policy_id,
            claim_type=o.claim_type,
            claimed_amount=o.claimed_amount,
            incident_date=o.incident_date,
            submitted_on=o.created_at.date(),
            status=o.status,
        )
        for o in rows
    ]


def _duplicate_documents(claim: Claim) -> list[str]:
    """Claim numbers of other claims (any customer) that carry a byte-identical document."""
    hashes = [d.sha256 for d in claim.documents if d.sha256]
    if not hashes:
        return []
    rows = db.session.execute(
        select(Claim.claim_number)
        .join(ClaimDocument, ClaimDocument.claim_id == Claim.id)
        .where(ClaimDocument.sha256.in_(hashes), Claim.id != claim.id)
        .distinct()
        .order_by(Claim.claim_number)
    ).scalars()
    return list(rows)


def _insights(claim: Claim, policy: Any) -> dict[str, Any]:
    others = _other_claims(claim)
    approved = approved_total(claim.policy_id, exclude_claim_id=claim.id)
    start = policy.start_date if policy is not None else None
    remaining = remaining_sum_insured(policy.sum_insured, approved) if policy is not None else None
    submitted = claim.created_at.date()
    scan = scan_text(claim.description)
    return {
        "timeline": sig.timeline(
            policy_start=start,
            policy_end=policy.end_date if policy is not None else None,
            incident_date=claim.incident_date,
            submitted_on=submitted,
            others=others,
            approved_on_policy=approved,
        ),
        "signals": sig.fraud_signals(
            claim_type=claim.claim_type,
            claimed_amount=claim.claimed_amount,
            remaining_sum_insured=remaining,
            policy_start=start,
            incident_date=claim.incident_date,
            submitted_on=submitted,
            others=others,
            duplicate_documents=_duplicate_documents(claim),
            text_flags=scan.flags,
        ),
        "text_flags": scan.flags,
    }


def claim_insights(principal: Principal, claim_id: uuid.UUID) -> dict[str, Any]:
    """FR-CLM-10: policy timeline and fraud signals for the claims administrator (signals only, never a decision)."""
    if principal.role != ROLE_ADMIN:
        raise Forbidden()
    claim = _load(claim_id)
    policy = policy_client.get_policy(claim.policy_id)
    return {"claim_id": str(claim.id), **_insights(claim, policy), "note": sig.NOTE}


def review_bundle(principal: Principal, claim_id: uuid.UUID) -> dict[str, Any]:
    """FR-AI-13: what the AI claim reviewer may see. No customer identity (name, contact, KYC, customer_id).

    Eligibility is recomputed here, by the owner of the rules, against the live policy (fail closed: 503 when the
    policy service is unavailable, so the reviewer retries rather than reviewing without it).
    """
    _ensure_review_client(principal)
    claim = _load(claim_id)
    already_approved = approved_total(claim.policy_id, exclude_claim_id=claim.id)
    policy = policy_client.get_policy(claim.policy_id)
    policy_view = None
    problems: list[dict[str, str]] = [{"field": "policy_id", "issue": "policy not found"}]
    if policy is not None:
        problems = eligibility_problems(
            policy,
            incident_date=claim.incident_date,
            claimed_amount=claim.claimed_amount,
            claimed_currency=claim.currency,
            already_approved=already_approved,
            today=datetime.now(UTC).date(),
        )
        policy_view = {
            "product_code": policy.product_code,
            "product_line": policy.product_line,
            "status": policy.status,
            "start_date": policy.start_date.isoformat() if policy.start_date else None,
            "end_date": policy.end_date.isoformat() if policy.end_date else None,
            "sum_insured": money(policy.sum_insured, policy.currency),
            "remaining_sum_insured": money(
                remaining_sum_insured(policy.sum_insured, already_approved), policy.currency
            ),
        }
    return {
        "claim": {
            "id": str(claim.id),
            "claim_number": claim.claim_number,
            "claim_type": claim.claim_type,
            "incident_date": claim.incident_date.isoformat(),
            # Personal data in the customer's text never reaches the model (FR-AI-13); flags say what was removed.
            "description": scan_text(claim.description).redacted,
            "description_flags": scan_text(claim.description).flags,
            "claimed_amount": claim.claimed_money,
            "status": claim.status,
            "submitted_on": claim.created_at.date().isoformat(),
            "version": claim.version,
        },
        "policy": policy_view,
        "eligibility_problems": problems,
        "documents": [
            {
                "id": str(document.id),
                "document_type": document.document_type,
                "mime_type": document.mime_type,
                "size_bytes": document.size_bytes,
                "uploaded_on": document.created_at.date().isoformat(),
            }
            for document in claim.documents
        ],
        "previous_claims": _previous_claims(claim),
        # Dates only; fraud signals are for the administrator and are deliberately not sent to the AI reviewer.
        "timeline": _insights(claim, policy)["timeline"],
    }


def document_content(principal: Principal, claim_id: uuid.UUID, document_id: uuid.UUID) -> tuple[bytes, str]:
    """FR-AI-13: the bytes of one claim document, for the AI claim reviewer only."""
    _ensure_review_client(principal)
    document = db.session.execute(
        select(ClaimDocument).where(ClaimDocument.id == document_id, ClaimDocument.claim_id == claim_id)
    ).scalar_one_or_none()
    if document is None:
        raise NotFound("Document not found.", code="DOCUMENT_NOT_FOUND")
    return get_storage(current_app).load(document.storage_key), document.mime_type


# --------------------------------------------------------------------------- admin


def stats() -> dict[str, Any]:
    rows = dict(db.session.execute(select(Claim.status, func.count()).group_by(Claim.status)).all())
    by_status = {status: int(rows.get(status, 0)) for status in sm.STATUSES}
    total_claimed = int(db.session.execute(select(func.coalesce(func.sum(Claim.claimed_amount), 0))).scalar_one())
    total_approved = int(
        db.session.execute(
            select(func.coalesce(func.sum(Claim.approved_amount), 0)).where(Claim.status.in_(sm.COMMITTED_STATUSES))
        ).scalar_one()
    )
    approved = by_status[sm.APPROVED] + by_status[sm.SETTLED]
    decided = approved + by_status[sm.REJECTED]
    return {
        "claims_total": sum(by_status.values()),
        "by_status": by_status,
        "pending_review": by_status[sm.SUBMITTED] + by_status[sm.UNDER_REVIEW],
        "total_claimed": {"amount": total_claimed, "currency": "INR"},
        "total_approved": {"amount": total_approved, "currency": "INR"},
        "approval_rate": round(approved / decided, 4) if decided else None,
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
