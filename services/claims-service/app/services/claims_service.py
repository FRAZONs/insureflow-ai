"""Claim use cases: submission, ownership, status changes, documents (FR-CLM-01..09)."""

from __future__ import annotations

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
from insureflow_common.storage import get_storage, read_validated_upload

from ..clients import policy_client
from ..domain import DomainError, InvalidDecision, InvalidTransition
from ..domain import claim_state as sm
from ..domain.eligibility import eligibility_problems, format_claim_number, is_owner, remaining_sum_insured
from ..extensions import db
from ..models import CLAIM_NUMBER_SEQ, AuditLog, Claim, ClaimDocument, ClaimHistory, OutboxEvent

log = logging.getLogger(__name__)

PRODUCER = "claims-service"
SYSTEM_ACTOR = "billing-service"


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
