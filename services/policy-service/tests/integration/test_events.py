"""Consumer effects tested directly (no RabbitMQ)."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, date, datetime

from sqlalchemy import func, select

from app.domain.policy_rules import coverage_end
from app.events import apply_payment_succeeded, handle_event, worker_consumer
from app.extensions import db
from app.models import AuditLog, OutboxEvent, Policy, PolicyEvent, ProcessedEvent
from app.services import policies_service
from insureflow_common.events import make_envelope

from .conftest import CLIENT_ID, admin_headers


def _succeeded(policy_id: str, payment_id: str | None = None) -> dict:
    return make_envelope(
        "payment.succeeded",
        {
            "payment_id": payment_id or str(uuid.uuid4()),
            "policy_id": policy_id,
            "customer_id": CLIENT_ID,
            "amount": {"amount": 1_250_000, "currency": "INR"},
            "invoice_id": str(uuid.uuid4()),
            "paid_at": "2026-12-01T10:00:00Z",
        },
        "billing-service",
    )


def _outbox(event_type: str) -> list[OutboxEvent]:
    return db.session.execute(select(OutboxEvent).where(OutboxEvent.event_type == event_type)).scalars().all()


def test_payment_succeeded_activates_policy(app, make_policy):
    """FR-POL-06/10: payment.succeeded -> ACTIVE, policy number, dates, policy.activated in the outbox."""
    policy_id = make_policy(term_years=2)
    with app.app_context():
        assert handle_event(_succeeded(policy_id)) is True
        policy = db.session.get(Policy, uuid.UUID(policy_id))
        today = datetime.now(UTC).date()
        assert policy.status == "ACTIVE"
        assert re.fullmatch(rf"IF-HEALTH-{today.year}-\d{{6}}", policy.policy_number)
        assert policy.start_date == today
        assert policy.end_date == coverage_end(today, 2)
        assert policy.version == 2
        (event,) = _outbox("policy.activated")
        data = event.envelope["data"]
        assert data["policy_number"] == policy.policy_number and data["product_line"] == "HEALTH"
        assert data["sum_insured"] == {"amount": 50_000_000, "currency": "INR"}
        assert data["start_date"] == today.isoformat() and data["end_date"] == policy.end_date.isoformat()


def test_effect_function_directly_with_fixed_date(app, make_policy):
    """FR-POL-10: start_date = today, end_date = start + term - 1 day (effect called without a broker)."""
    policy_id = make_policy()
    with app.app_context():
        apply_payment_succeeded(_succeeded(policy_id), today=date(2026, 12, 1))
        db.session.commit()
        policy = db.session.get(Policy, uuid.UUID(policy_id))
        assert policy.start_date == date(2026, 12, 1) and policy.end_date == date(2027, 11, 30)
        assert policy.policy_number.startswith("IF-HEALTH-2026-")


def test_duplicate_delivery_has_effect_once(app, make_policy):
    """ADR-08: the same event_id delivered twice activates once and emits one policy.activated."""
    policy_id = make_policy()
    envelope = _succeeded(policy_id)
    with app.app_context():
        assert handle_event(envelope) is True
        number = db.session.get(Policy, uuid.UUID(policy_id)).policy_number
        assert handle_event(envelope) is False
        db.session.expire_all()
        assert db.session.get(Policy, uuid.UUID(policy_id)).policy_number == number
        assert len(_outbox("policy.activated")) == 1
        assert db.session.execute(select(func.count()).select_from(ProcessedEvent)).scalar_one() == 1


def test_policy_numbers_are_unique(app, make_policy):
    """FR-POL-10."""
    ids = [make_policy(), make_policy()]
    with app.app_context():
        for policy_id in ids:
            handle_event(_succeeded(policy_id))
        numbers = {db.session.get(Policy, uuid.UUID(p)).policy_number for p in ids}
        assert len(numbers) == 2


def test_second_payment_for_active_policy_is_recorded_not_reapplied(app, make_policy):
    policy_id = make_policy()
    with app.app_context():
        handle_event(_succeeded(policy_id))
        assert handle_event(_succeeded(policy_id)) is True  # different event_id
        kinds = db.session.execute(select(PolicyEvent.event_type).where(PolicyEvent.policy_id == uuid.UUID(policy_id)))
        assert "PAYMENT_DUPLICATE" in kinds.scalars().all()
        assert len(_outbox("policy.activated")) == 1


def test_payment_for_cancelled_policy_does_not_activate(app, make_policy):
    policy_id = make_policy(status="CANCELLED")
    with app.app_context():
        handle_event(_succeeded(policy_id))
        assert db.session.get(Policy, uuid.UUID(policy_id)).status == "CANCELLED"


def test_payment_for_unknown_policy_is_acknowledged(app):
    with app.app_context():
        assert handle_event(_succeeded(str(uuid.uuid4()))) is True
        assert handle_event(_succeeded("not-a-uuid")) is True


def test_payment_failed_is_recorded_only(app, make_policy):
    """ARCHITECTURE §4.2: payment.failed records the attempt; status unchanged."""
    policy_id = make_policy()
    envelope = make_envelope(
        "payment.failed",
        {"payment_id": str(uuid.uuid4()), "policy_id": policy_id, "customer_id": CLIENT_ID, "reason": "DECLINED"},
        "billing-service",
    )
    with app.app_context():
        assert handle_event(envelope) is True
        assert handle_event(envelope) is False
        assert db.session.get(Policy, uuid.UUID(policy_id)).status == "PENDING_PAYMENT"
        rows = db.session.execute(select(PolicyEvent).where(PolicyEvent.event_type == "PAYMENT_FAILED")).scalars().all()
        assert len(rows) == 1 and rows[0].details["reason"] == "DECLINED"


def test_payment_refunded_is_recorded(app, make_policy):
    policy_id = make_policy(status="CANCELLED")
    envelope = make_envelope(
        "payment.refunded",
        {
            "payment_id": str(uuid.uuid4()),
            "refund_id": str(uuid.uuid4()),
            "policy_id": policy_id,
            "customer_id": CLIENT_ID,
            "amount": {"amount": 100, "currency": "INR"},
        },
        "billing-service",
    )
    with app.app_context():
        assert handle_event(envelope) is True
        count = db.session.execute(
            select(func.count()).select_from(PolicyEvent).where(PolicyEvent.event_type == "PAYMENT_REFUNDED")
        ).scalar_one()
        assert count == 1


def test_unknown_event_type_is_ignored(app):
    with app.app_context():
        assert handle_event(make_envelope("claim.approved", {}, "claims-service")) is False


def test_worker_consumer_binding():
    consumer = worker_consumer()
    assert consumer["queue"] == "policy-service.events"
    assert {"payment.succeeded", "payment.failed"} <= set(consumer["routing_keys"])
    assert consumer["handler"] is handle_event


def test_activated_policy_visible_to_client_api(app, client, make_policy):
    policy_id = make_policy()
    with app.app_context():
        handle_event(_succeeded(policy_id))
    body = client.get(f"/api/policies/{policy_id}", headers=admin_headers()).get_json()
    assert body["status"] == "ACTIVE" and body["amount_due"]["amount"] == 0 and body["start_date"]


def test_expire_due_policies_is_idempotent(app, make_policy):
    """FR-POL-09: ACTIVE past end_date -> EXPIRED; running again changes nothing."""
    expired_id = make_policy(status="ACTIVE", start_date=date(2025, 1, 1), end_date=date(2025, 12, 31))
    current_id = make_policy(status="ACTIVE", start_date=date(2026, 1, 1), end_date=date(2026, 12, 31))
    with app.app_context():
        assert policies_service.expire_due_policies(today=date(2026, 6, 1)) == 1
        assert policies_service.expire_due_policies(today=date(2026, 6, 1)) == 0
        assert db.session.get(Policy, uuid.UUID(expired_id)).status == "EXPIRED"
        assert db.session.get(Policy, uuid.UUID(current_id)).status == "ACTIVE"
        assert len(_outbox("policy.expired")) == 1
        actions = db.session.execute(select(AuditLog.action)).scalars().all()
        assert "POLICY_EXPIRED" in actions
