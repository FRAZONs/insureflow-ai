"""Policy use cases: apply from a quote, read with ownership, review, cancel, expire (FR-POL-03..11)."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import Sequence, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError

from insureflow_common import ROLE_ADMIN, ROLE_AGENT, ROLE_CLIENT
from insureflow_common.auth import Principal
from insureflow_common.errors import BusinessRuleViolation, Conflict, Forbidden, NotFound
from insureflow_common.events import add_event
from insureflow_common.models import record_audit
from insureflow_common.pagination import paginate

from .. import clients
from ..domain import policy_rules, policy_state
from ..domain.policy_state import (
    ACTIVE,
    CANCELLED,
    EXPIRED,
    PENDING_PAYMENT,
    PENDING_REVIEW,
    REJECTED,
    InvalidTransition,
    QuoteDeclined,
)
from ..extensions import db
from ..models import AuditLog, OutboxEvent, Policy, PolicyEvent, Product

PRODUCER = "policy-service"
POLICY_NUMBER_SEQ = Sequence("policy_number_seq")


# --------------------------------------------------------------------------- helpers


def _not_found() -> NotFound:
    return NotFound("Policy not found.", code="POLICY_NOT_FOUND")


def _today() -> date:
    return datetime.now(UTC).date()


def can_access_customer(principal: Principal, customer_id: uuid.UUID | str) -> bool:
    """skill.md §10.4: CLIENT owns it, AGENT is assigned to the customer, ADMIN sees all."""
    if principal.role == ROLE_ADMIN:
        return True
    if principal.role == ROLE_CLIENT:
        return str(customer_id) == principal.sub
    if principal.role == ROLE_AGENT:
        return clients.assigned_agent_id(customer_id) == principal.sub
    return False


def transition(policy: Policy, to_status: str, event_type: str, details: dict[str, Any] | None = None) -> None:
    """Apply a validated status change and record it in policy_events (same transaction)."""
    from_status = policy.status
    try:
        policy_state.assert_transition(from_status, to_status)
    except InvalidTransition as exc:
        raise Conflict(str(exc), code="INVALID_TRANSITION") from exc
    policy.status = to_status
    db.session.add(
        PolicyEvent(
            policy_id=policy.id,
            event_type=event_type,
            from_status=from_status,
            to_status=to_status,
            details=details or {},
        )
    )


def commit() -> None:
    try:
        db.session.commit()
    except StaleDataError as exc:
        db.session.rollback()
        raise Conflict("The policy was modified concurrently. Retry.", code="CONCURRENT_MODIFICATION") from exc


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


# --------------------------------------------------------------------------- create (FR-POL-03/05/06)


def create_policy(principal: Principal, quote_id: uuid.UUID) -> Policy:
    quote = clients.get_quote(quote_id)
    if quote is None:
        raise NotFound("Quote not found.", code="QUOTE_NOT_FOUND")
    customer_id = str(quote.get("customer_id"))
    if principal.role == ROLE_CLIENT and customer_id != principal.sub:
        raise NotFound("Quote not found.", code="QUOTE_NOT_FOUND")

    # KYC must be VERIFIED; fail closed when the customer service is down (ARCHITECTURE §4.1).
    summary = clients.get_customer_summary(customer_id)
    if principal.role == ROLE_AGENT and (summary is None or summary.get("assigned_agent_id") != principal.sub):
        raise NotFound("Quote not found.", code="QUOTE_NOT_FOUND")

    if quote.get("status") != "ACCEPTED":
        raise Conflict("The quote must be accepted before applying.", code="QUOTE_NOT_ACCEPTED")
    valid_until = _parse_dt(quote.get("valid_until"))
    if valid_until is not None and valid_until < datetime.now(UTC):
        raise Conflict("The quote has expired. Request a new quote.", code="QUOTE_EXPIRED")
    if summary is None or summary.get("kyc_status") != "VERIFIED":
        raise BusinessRuleViolation("KYC must be verified before applying for a policy.", code="KYC_NOT_VERIFIED")
    try:
        status = policy_state.initial_status(quote.get("decision", ""))
    except QuoteDeclined as exc:
        raise BusinessRuleViolation("The quote was declined by underwriting.", code="QUOTE_DECLINED") from exc

    product = db.session.execute(select(Product).where(Product.code == quote.get("product_code"))).scalar_one_or_none()
    if product is None:
        raise BusinessRuleViolation("The quoted product does not exist.", code="PRODUCT_NOT_FOUND")
    if not product.is_active:
        raise BusinessRuleViolation("The quoted product is no longer sold.", code="PRODUCT_INACTIVE")

    if db.session.execute(select(Policy.id).where(Policy.quote_id == quote_id)).first() is not None:
        raise Conflict("A policy already exists for this quote.", code="POLICY_ALREADY_EXISTS")

    policy = Policy(
        id=uuid.uuid4(),
        customer_id=uuid.UUID(customer_id),
        quote_id=quote_id,
        product_id=product.id,
        product_code=product.code,
        product_name=product.name,
        product_line=product.line,
        status=status,
        sum_insured_amount=int(quote["sum_insured"]["amount"]),
        premium_amount=int(quote["premium"]["amount"]),
        currency=quote["premium"].get("currency", "INR"),
        term_years=int(quote["term_years"]),
        decision=quote["decision"],
        decision_reasons=list(quote.get("decision_reasons") or []),
    )
    db.session.add(policy)
    db.session.add(
        PolicyEvent(policy_id=policy.id, event_type="APPLICATION_CREATED", from_status=None, to_status=status)
    )
    record_audit(
        db.session,
        AuditLog,
        "POLICY_CREATED",
        "policy",
        policy.id,
        details={"quote_id": str(quote_id), "status": status, "decision": policy.decision},
    )
    try:
        db.session.flush()
    except IntegrityError as exc:
        db.session.rollback()
        raise Conflict("A policy already exists for this quote.", code="POLICY_ALREADY_EXISTS") from exc
    try:
        # No partial policy: if the conversion fails, the transaction is rolled back.
        clients.convert_quote(quote_id, policy.id)
    except Exception:
        db.session.rollback()
        raise
    commit()
    return policy


# --------------------------------------------------------------------------- read (FR-POL-11)


def get_policy(principal: Principal, policy_id: uuid.UUID) -> Policy:
    policy = db.session.get(Policy, policy_id)
    if policy is None or not can_access_customer(principal, policy.customer_id):
        raise _not_found()
    return policy


def get_policy_internal(policy_id: uuid.UUID) -> Policy:
    policy = db.session.get(Policy, policy_id)
    if policy is None:
        raise _not_found()
    return policy


def list_policies(principal: Principal, query: dict[str, Any]) -> dict:
    stmt = select(Policy).order_by(Policy.created_at.desc())
    customer_id = query.get("customer_id")
    if principal.role == ROLE_CLIENT:
        stmt = stmt.where(Policy.customer_id == uuid.UUID(principal.sub))
    elif principal.role == ROLE_AGENT:
        # There is no "list my customers" contract yet, so an AGENT lists one assigned customer at a time.
        if customer_id is None:
            raise BusinessRuleViolation("AGENT must filter by customer_id.", code="CUSTOMER_ID_REQUIRED")
        if not can_access_customer(principal, customer_id):
            raise Forbidden("You are not assigned to this customer.")
        stmt = stmt.where(Policy.customer_id == customer_id)
    elif customer_id is not None:
        stmt = stmt.where(Policy.customer_id == customer_id)
    if query.get("status"):
        stmt = stmt.where(Policy.status == query["status"])
    if query.get("line"):
        stmt = stmt.where(Policy.product_line == query["line"])
    return paginate(db.session, stmt, query["page"], query["per_page"])


# --------------------------------------------------------------------------- admin review (FR-POL-04/05)


def review_policy(policy_id: uuid.UUID, decision: str, reason: str | None) -> Policy:
    policy = db.session.get(Policy, policy_id)
    if policy is None:
        raise _not_found()
    if policy.status != PENDING_REVIEW:
        raise Conflict(
            f"Only policies in {PENDING_REVIEW} can be reviewed (current status {policy.status}).",
            code="INVALID_TRANSITION",
        )
    to_status = PENDING_PAYMENT if decision == "APPROVE" else REJECTED
    transition(policy, to_status, f"REVIEW_{decision}D", {"reason": reason})
    policy.review_reason = reason
    action = "POLICY_APPROVED" if decision == "APPROVE" else "POLICY_REJECTED"
    record_audit(db.session, AuditLog, action, "policy", policy.id, details={"reason": reason})
    commit()
    return policy


# --------------------------------------------------------------------------- cancel (FR-POL-08)


def cancel_policy(principal: Principal, policy_id: uuid.UUID, reason: str, today: date | None = None) -> Policy:
    policy = db.session.get(Policy, policy_id)
    if policy is None:
        raise _not_found()
    if principal.role == ROLE_CLIENT and str(policy.customer_id) != principal.sub:
        raise _not_found()
    today = today or _today()
    was_active = policy.status == ACTIVE
    transition(policy, CANCELLED, "CANCELLED", {"reason": reason})
    policy.cancellation_reason = reason
    policy.cancelled_at = datetime.now(UTC)
    details: dict[str, Any] = {"reason": reason, "previous_status": "ACTIVE" if was_active else PENDING_PAYMENT}
    if was_active:
        refund = policy_rules.cancellation_refund(policy.premium_amount, policy.start_date, policy.end_date, today)
        details["refund_amount"] = refund
        add_event(
            db.session,
            OutboxEvent,
            "policy.cancel_requested",
            {
                "policy_id": str(policy.id),
                "customer_id": str(policy.customer_id),
                "refund_amount": {"amount": refund, "currency": policy.currency},
                "reason": reason,
            },
            PRODUCER,
        )
    add_event(
        db.session,
        OutboxEvent,
        "policy.cancelled",
        {"policy_id": str(policy.id), "customer_id": str(policy.customer_id)},
        PRODUCER,
    )
    record_audit(db.session, AuditLog, "POLICY_CANCELLED", "policy", policy.id, details=details)
    commit()
    return policy


# --------------------------------------------------------------------------- activation (payment.succeeded)


def next_policy_number(line: str, year: int) -> str:
    seq = db.session.execute(select(POLICY_NUMBER_SEQ.next_value())).scalar_one()
    return policy_rules.format_policy_number(line, year, int(seq))


def activate(policy: Policy, payment_id: str | None, today: date | None = None) -> None:
    """PENDING_PAYMENT -> ACTIVE: assign number and dates, emit policy.activated (caller commits)."""
    start = today or _today()
    transition(policy, ACTIVE, "ACTIVATED", {"payment_id": payment_id})
    policy.start_date = start
    policy.end_date = policy_rules.coverage_end(start, policy.term_years)
    policy.policy_number = next_policy_number(policy.product_line, start.year)
    policy.activated_at = datetime.now(UTC)
    policy.last_payment_id = uuid.UUID(payment_id) if payment_id else None
    add_event(
        db.session,
        OutboxEvent,
        "policy.activated",
        {
            "policy_id": str(policy.id),
            "policy_number": policy.policy_number,
            "customer_id": str(policy.customer_id),
            "product_line": policy.product_line,
            "sum_insured": {"amount": policy.sum_insured_amount, "currency": policy.currency},
            "start_date": policy.start_date.isoformat(),
            "end_date": policy.end_date.isoformat(),
        },
        PRODUCER,
    )
    record_audit(
        db.session,
        AuditLog,
        "POLICY_ACTIVATED",
        "policy",
        policy.id,
        details={"policy_number": policy.policy_number, "payment_id": payment_id},
        actor_id="billing-service",
        actor_role="SYSTEM",
    )


# --------------------------------------------------------------------------- expiry (FR-POL-09)


def expire_due_policies(today: date | None = None) -> int:
    """Mark ACTIVE policies whose end_date has passed as EXPIRED. Idempotent."""
    today = today or _today()
    due = db.session.execute(select(Policy).where(Policy.status == ACTIVE, Policy.end_date < today)).scalars().all()
    for policy in due:
        transition(policy, EXPIRED, "EXPIRED")
        add_event(
            db.session,
            OutboxEvent,
            "policy.expired",
            {"policy_id": str(policy.id), "customer_id": str(policy.customer_id)},
            PRODUCER,
        )
        record_audit(
            db.session, AuditLog, "POLICY_EXPIRED", "policy", policy.id, actor_id="scheduler", actor_role="SYSTEM"
        )
    commit()
    return len(due)


# --------------------------------------------------------------------------- admin stats / audit


def stats() -> dict[str, Any]:
    by_status = dict(db.session.execute(select(Policy.status, func.count()).group_by(Policy.status)).all())
    by_line = dict(db.session.execute(select(Policy.product_line, func.count()).group_by(Policy.product_line)).all())
    active_si, active_premium = db.session.execute(
        select(
            func.coalesce(func.sum(Policy.sum_insured_amount), 0), func.coalesce(func.sum(Policy.premium_amount), 0)
        ).where(Policy.status == ACTIVE)
    ).one()
    products_total = db.session.execute(select(func.count(Product.id))).scalar_one()
    products_active = db.session.execute(select(func.count(Product.id)).where(Product.is_active.is_(True))).scalar_one()
    return {
        "policies_total": sum(by_status.values()),
        "by_status": {s: by_status.get(s, 0) for s in policy_state.STATUSES},
        "by_line": {line: by_line.get(line, 0) for line in policy_rules.LINES},
        "active_sum_insured": {"amount": int(active_si), "currency": "INR"},
        "active_premium": {"amount": int(active_premium), "currency": "INR"},
        "products_total": products_total,
        "products_active": products_active,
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
