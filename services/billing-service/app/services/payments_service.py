"""Payment, invoice and refund use cases (FR-BIL-01..08, FR-BIL-10)."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import select

from insureflow_common.auth import Principal
from insureflow_common.errors import (
    BusinessRuleViolation,
    Conflict,
    DependencyUnavailable,
    NotFound,
    PaymentDeclined,
    ValidationFailed,
)
from insureflow_common.events import add_event
from insureflow_common.models import record_audit
from insureflow_common.pagination import paginate

from ..clients import policy_client
from ..config import SERVICE_NAME
from ..domain import billing, gateway
from ..extensions import db
from ..models import INVOICE_NUMBER_SEQ, AuditLog, Invoice, InvoiceLine, OutboxEvent, Payment, Refund
from ..schemas import PaymentSchema, RefundSchema
from . import idempotency, settings_service
from .idempotency import Outcome, ReplayAvailable

ADMIN = "ADMIN"


def money(amount: int, currency: str = "INR") -> dict[str, Any]:
    return {"amount": int(amount), "currency": currency}


def iso_z(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def payment_view(p: Payment) -> dict[str, Any]:
    return {
        "id": p.id,
        "type": p.type,
        "status": p.status,
        "customer_id": p.customer_id,
        "policy_id": p.policy_id,
        "claim_id": p.claim_id,
        "amount": money(p.amount, p.currency),
        "premium": money(p.premium_amount, p.currency),
        "tax": money(p.tax_amount, p.currency),
        "tax_rate_bps": p.tax_rate_bps,
        "refunded_amount": money(p.refunded_amount, p.currency),
        "card_brand": p.card_brand,
        "card_last4": p.card_last4,
        "gateway_ref": p.gateway_ref,
        "failure_reason": p.failure_reason,
        "invoice_id": p.invoice.id if p.invoice is not None else None,
        "paid_at": p.paid_at,
        "created_at": p.created_at,
        "updated_at": p.updated_at,
    }


def invoice_view(inv: Invoice) -> dict[str, Any]:
    return {
        "id": inv.id,
        "invoice_number": inv.invoice_number,
        "payment_id": inv.payment_id,
        "customer_id": inv.customer_id,
        "policy_id": inv.policy_id,
        "subtotal": money(inv.subtotal, inv.currency),
        "tax": money(inv.tax_amount, inv.currency),
        "tax_rate_bps": inv.tax_rate_bps,
        "total": money(inv.total, inv.currency),
        "lines": [
            {"line_no": line.line_no, "description": line.description, "amount": money(line.amount, inv.currency)}
            for line in inv.lines
        ],
        "issued_at": inv.issued_at,
        "simulated": True,
    }


# --------------------------------------------------------------------------- create payment


def create_payment(principal: Principal, key: uuid.UUID, data: dict[str, Any]) -> Outcome:
    """FR-BIL-01/02/05/06/08: charge the premium + GST of a PENDING_PAYMENT policy owned by the caller."""
    req_hash = idempotency.request_hash("POST /api/payments", data)
    replay = idempotency.find_replay(principal.sub, key, req_hash)
    if replay is not None:
        return replay

    policy = policy_client.get_policy(data["policy_id"])
    if policy is None or str(policy.get("customer_id")) != principal.sub:
        raise NotFound("Policy not found.", code="POLICY_NOT_FOUND")
    if policy.get("status") != "PENDING_PAYMENT":
        raise Conflict("The policy is not awaiting payment.", code="POLICY_NOT_PAYABLE")
    premium = policy["premium"]
    if premium.get("currency") != "INR" or premium["amount"] <= 0:
        raise DependencyUnavailable("The policy service returned an invalid premium.")
    policy_id = uuid.UUID(str(policy["id"]))
    already_paid = db.session.execute(
        select(Payment.id).where(
            Payment.policy_id == policy_id,
            Payment.type == billing.TYPE_PREMIUM,
            Payment.status.in_(billing.COLLECTED_STATUSES),
        )
    ).first()
    if already_paid is not None:
        raise Conflict("This policy has already been paid.", code="POLICY_ALREADY_PAID")

    charge = billing.charge_for_premium(premium["amount"], settings_service.tax_rate_bps())

    try:
        record = idempotency.reserve(principal.sub, key, req_hash)
    except ReplayAvailable as replay_exc:
        return replay_exc.outcome

    payment = Payment(
        type=billing.TYPE_PREMIUM,
        status=billing.PENDING,
        customer_id=uuid.UUID(principal.sub),
        policy_id=policy_id,
        premium_amount=charge.premium,
        tax_amount=charge.tax,
        tax_rate_bps=charge.tax_rate_bps,
        amount=charge.total,
        refunded_amount=0,
        currency="INR",
        payment_token=data["payment_token"],
        card_brand=data.get("brand"),
        card_last4=data.get("last4"),
    )
    db.session.add(payment)
    db.session.flush()

    result = gateway.charge(data["payment_token"], charge.total, "INR")
    if result.approved:
        outcome = _on_approved(payment, charge, result)
    elif result.outcome == gateway.TIMEOUT:
        payment.failure_reason = "GATEWAY_TIMEOUT"
        record_audit(db.session, AuditLog, "PAYMENT_PENDING", "payment", payment.id, details={"reason": "timeout"})
        db.session.flush()
        outcome = Outcome(status=202, body=_dump_payment(payment))
    else:
        return _on_declined(record, payment, result)

    outcome.headers["Location"] = f"/api/payments/{payment.id}"
    idempotency.store(record, outcome.status, outcome.body)
    db.session.commit()
    return outcome


def _on_approved(payment: Payment, charge: billing.Charge, result: gateway.ChargeResult) -> Outcome:
    now = datetime.now(UTC)
    payment.status = billing.SUCCEEDED
    payment.paid_at = now
    payment.gateway_ref = result.gateway_ref
    payment.card_brand = result.brand
    payment.card_last4 = result.last4

    seq = db.session.execute(select(INVOICE_NUMBER_SEQ.next_value())).scalar_one()
    invoice = Invoice(
        invoice_number=billing.invoice_number(now.year, seq),
        payment=payment,
        customer_id=payment.customer_id,
        policy_id=payment.policy_id,
        subtotal=charge.premium,
        tax_amount=charge.tax,
        tax_rate_bps=charge.tax_rate_bps,
        total=charge.total,
        currency="INR",
        issued_at=now,
    )
    for line_no, (description, amount) in enumerate(billing.invoice_lines(charge), start=1):
        invoice.lines.append(InvoiceLine(line_no=line_no, description=description, amount=amount))
    db.session.add(invoice)
    db.session.flush()

    add_event(
        db.session,
        OutboxEvent,
        "payment.succeeded",
        {
            "payment_id": str(payment.id),
            "policy_id": str(payment.policy_id),
            "customer_id": str(payment.customer_id),
            "amount": money(payment.amount),
            "invoice_id": str(invoice.id),
            "paid_at": iso_z(now),
        },
        SERVICE_NAME,
    )
    record_audit(
        db.session,
        AuditLog,
        "PAYMENT_SUCCEEDED",
        "payment",
        payment.id,
        details={"policy_id": str(payment.policy_id), "amount": payment.amount, "invoice": invoice.invoice_number},
    )
    db.session.flush()
    return Outcome(status=201, body=_dump_payment(payment))


def _on_declined(record, payment: Payment, result: gateway.ChargeResult) -> Outcome:
    reason = (result.decline_code or "declined").upper()
    payment.status = billing.FAILED
    payment.failure_reason = reason
    add_event(
        db.session,
        OutboxEvent,
        "payment.failed",
        {
            "payment_id": str(payment.id),
            "policy_id": str(payment.policy_id),
            "customer_id": str(payment.customer_id),
            "reason": reason,
        },
        SERVICE_NAME,
    )
    record_audit(
        db.session, AuditLog, "PAYMENT_FAILED", "payment", payment.id, outcome="FAILURE", details={"reason": reason}
    )
    error = PaymentDeclined(
        result.message,
        details=[{"field": "payment_id", "issue": str(payment.id)}, {"field": "reason", "issue": reason}],
    )
    idempotency.store(record, error.status, {"code": error.code, "message": error.message, "details": error.details})
    db.session.commit()
    raise error


def _dump_payment(payment: Payment) -> dict[str, Any]:
    return PaymentSchema().dump(payment_view(payment))


# --------------------------------------------------------------------------- queries


def get_payment(principal: Principal, payment_id: uuid.UUID) -> Payment:
    payment = db.session.get(Payment, payment_id)
    if payment is None or (principal.role != ADMIN and str(payment.customer_id) != principal.sub):
        raise NotFound("Payment not found.", code="PAYMENT_NOT_FOUND")
    return payment


def list_payments(query: dict[str, Any]) -> dict[str, Any]:
    stmt = select(Payment).order_by(Payment.created_at.desc())
    if query.get("status"):
        stmt = stmt.where(Payment.status == query["status"])
    if query.get("type"):
        stmt = stmt.where(Payment.type == query["type"])
    if query.get("date_from"):
        stmt = stmt.where(Payment.created_at >= _start_of(query["date_from"]))
    if query.get("date_to"):
        stmt = stmt.where(Payment.created_at < _start_of(query["date_to"]) + timedelta(days=1))
    return _page_of_views(stmt, query["page"], query["per_page"])


def list_customer_payments(principal: Principal, customer_id: uuid.UUID, page: int, per_page: int) -> dict[str, Any]:
    if principal.role != ADMIN and str(customer_id) != principal.sub:
        raise NotFound("Customer not found.", code="CUSTOMER_NOT_FOUND")
    stmt = select(Payment).where(Payment.customer_id == customer_id).order_by(Payment.created_at.desc())
    return _page_of_views(stmt, page, per_page)


def get_invoice(principal: Principal, invoice_id: uuid.UUID) -> dict[str, Any]:
    invoice = db.session.get(Invoice, invoice_id)
    if invoice is None or (principal.role != ADMIN and str(invoice.customer_id) != principal.sub):
        raise NotFound("Invoice not found.", code="INVOICE_NOT_FOUND")
    return invoice_view(invoice)


def _start_of(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=UTC)


def _page_of_views(stmt, page: int, per_page: int) -> dict[str, Any]:
    result = paginate(db.session, stmt, page, per_page)
    result["items"] = [payment_view(p) for p in result["items"]]
    return result


# --------------------------------------------------------------------------- refunds


def refund_payment(principal: Principal, payment_id: uuid.UUID, key: uuid.UUID, data: dict[str, Any]) -> Outcome:
    """FR-BIL-04/07/08: ADMIN refunds up to the refundable balance of a succeeded premium payment."""
    req_hash = idempotency.request_hash(f"POST /api/payments/{payment_id}/refund", data)
    replay = idempotency.find_replay(principal.sub, key, req_hash)
    if replay is not None:
        return replay

    payment = db.session.execute(select(Payment).where(Payment.id == payment_id).with_for_update()).scalar_one_or_none()
    if payment is None:
        raise NotFound("Payment not found.", code="PAYMENT_NOT_FOUND")
    if payment.type != billing.TYPE_PREMIUM or payment.status not in billing.REFUNDABLE_STATUSES:
        raise Conflict("Only succeeded premium payments can be refunded.", code="PAYMENT_NOT_REFUNDABLE")
    amount = data["amount"]["amount"]
    if amount <= 0:
        raise ValidationFailed(details=[{"field": "amount.amount", "issue": "must be greater than 0"}])
    if data["amount"]["currency"] != payment.currency:
        raise ValidationFailed(details=[{"field": "amount.currency", "issue": "must match the payment currency"}])
    try:
        new_status = billing.status_after_refund(payment.amount, payment.refunded_amount, amount)
    except ValueError as exc:
        raise BusinessRuleViolation(
            "The refund exceeds the refundable balance.",
            code="REFUND_EXCEEDS_BALANCE",
            details=[{"field": "amount.amount", "issue": f"max {payment.amount - payment.refunded_amount}"}],
        ) from exc

    try:
        record = idempotency.reserve(principal.sub, key, req_hash)
    except ReplayAvailable as replay_exc:
        return replay_exc.outcome

    refund = Refund(
        payment_id=payment.id, amount=amount, currency=payment.currency, reason=data["reason"], created_by=principal.sub
    )
    db.session.add(refund)
    payment.refunded_amount += amount
    payment.status = new_status
    db.session.flush()
    add_event(
        db.session,
        OutboxEvent,
        "payment.refunded",
        {
            "payment_id": str(payment.id),
            "refund_id": str(refund.id),
            "policy_id": str(payment.policy_id),
            "customer_id": str(payment.customer_id),
            "amount": money(amount, payment.currency),
        },
        SERVICE_NAME,
    )
    record_audit(
        db.session,
        AuditLog,
        "REFUND_ISSUED",
        "payment",
        payment.id,
        details={"refund_id": str(refund.id), "amount": amount, "status": new_status},
    )
    body = RefundSchema().dump(
        {
            "id": refund.id,
            "payment_id": payment.id,
            "amount": money(amount, payment.currency),
            "reason": refund.reason,
            "created_by": refund.created_by,
            "created_at": refund.created_at,
            "payment": payment_view(payment),
        }
    )
    outcome = Outcome(status=201, body=body, headers={"Location": f"/api/payments/{payment.id}"})
    idempotency.store(record, outcome.status, outcome.body)
    db.session.commit()
    return outcome
