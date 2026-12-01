"""Consumer for queue ``billing-service.events`` (docs/CONTRACTS.md §4).

``handle_event(envelope)`` is what the worker calls for every delivery, inside an app
context. It is idempotent: each ``event_id`` has its effect exactly once (``handle_once``).
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select

from insureflow_common.events import add_event, handle_once
from insureflow_common.models import record_audit

from ..config import SERVICE_NAME
from ..domain import billing, gateway
from ..extensions import db
from ..models import AuditLog, OutboxEvent, Payment, ProcessedEvent
from ..services.payments_service import iso_z, money

log = logging.getLogger(__name__)

ROUTING_KEYS = ("claim.approved",)


def on_claim_approved(envelope: dict[str, Any]) -> None:
    """FR-BIL-09: record a simulated payout for an approved claim and emit ``payout.succeeded``."""
    data = envelope["data"]
    claim_id = uuid.UUID(str(data["claim_id"]))
    approved = data["approved_amount"]
    amount = approved["amount"]
    if not isinstance(amount, int) or isinstance(amount, bool) or amount <= 0 or approved.get("currency") != "INR":
        raise ValueError("claim.approved carries an invalid approved_amount")

    existing = db.session.execute(
        select(Payment.id).where(Payment.claim_id == claim_id, Payment.type == billing.TYPE_PAYOUT)
    ).first()
    if existing is not None:  # a different event for the same claim: never pay twice
        log.warning("payout already exists for claim", extra={"claim_id": str(claim_id)})
        return

    now = datetime.now(UTC)
    payout = Payment(
        type=billing.TYPE_PAYOUT,
        status=billing.SUCCEEDED,
        customer_id=uuid.UUID(str(data["customer_id"])),
        policy_id=uuid.UUID(str(data["policy_id"])) if data.get("policy_id") else None,
        claim_id=claim_id,
        premium_amount=0,
        tax_amount=0,
        tax_rate_bps=0,
        amount=amount,
        refunded_amount=0,
        currency="INR",
        gateway_ref=gateway.payout(amount, "INR"),
        paid_at=now,
    )
    db.session.add(payout)
    db.session.flush()
    add_event(
        db.session,
        OutboxEvent,
        "payout.succeeded",
        {"payout_id": str(payout.id), "claim_id": str(claim_id), "amount": money(amount), "paid_at": iso_z(now)},
        SERVICE_NAME,
    )
    record_audit(
        db.session,
        AuditLog,
        "PAYOUT_SUCCEEDED",
        "payment",
        payout.id,
        actor_id="billing-worker",
        actor_role="SYSTEM",
        details={"claim_id": str(claim_id), "amount": amount, "event_id": envelope["event_id"]},
    )


HANDLERS = {"claim.approved": on_claim_approved}


def handle_event(envelope: dict[str, Any]) -> bool:
    """Apply an incoming event once. Returns False for duplicates and ignored event types."""
    handler = HANDLERS.get(envelope.get("event_type", ""))
    if handler is None:
        log.info("ignoring event", extra={"event_type": envelope.get("event_type")})
        return False
    return handle_once(db.session, ProcessedEvent, envelope, handler)
